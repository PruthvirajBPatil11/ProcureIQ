"""Local, bounded artifact service. No supplier connector, labels in planning, or orders."""
from collections import defaultdict
import csv
from datetime import date
from decimal import Decimal
import json
import logging
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from threading import Lock, RLock
from uuid import uuid4

from procure_iq.agents.event_scout.contracts import EventView
from procure_iq.agents.live_feed.contracts import load_settings as load_live_settings
from procure_iq.agents.live_feed.store import DB_RELATIVE, latest as latest_live_feed
from procure_iq.agents.event_scout.storage import ARTIFACTS as SCOUT_FILES, WORLD_FILES, verify as verify_scout
from procure_iq.api.schemas import ForecastView, OpportunityPage, OpportunityRow, PlanRequest, PlanView, ReplayView
from procure_iq.core.config import load_config
from procure_iq.explain.artifact import DEFAULT as EXPLANATION_FILE, verify_payload
from procure_iq.explain.decisions import opportunity as explain_opportunity, portfolio as explain_portfolio
from procure_iq.opportunity.settings import load_opportunity_settings
from procure_iq.optimize.budget_sweep import with_budget
from procure_iq.optimize.settings import load_optimizer_settings
from procure_iq.pipelines.plan import ARTIFACTS as PLAN_FILES, run_plan
from procure_iq.pipelines.rank import ARTIFACTS as RANK_FILES, verify_ranking
from procure_iq.pipelines.replay import ARTIFACTS as REPLAY_FILES, verify_replay
from procure_iq.playbook.schema import PlaybookDocument
from procure_iq.playbook.settings import load_playbook_settings
from procure_iq.playbook.storage import ARTIFACTS as PLAYBOOK_FILES, publish_playbook, verify_playbook
from procure_iq.simulate.market import read_rows
from procure_iq.simulate.settings import load_backtest_settings

LOG = logging.getLogger(__name__)
REPLAYS = {"standard": ("replay-v1", "1M · Balanced"), "small": ("normal-small-v1", "5k · Balanced"),
           "stress": ("stress-v1", "5k · Severe stress"), "greedy": ("greedy-small-v1", "5k · Greedy")}
RUN_PATTERN = re.compile(r"^[a-f0-9]{32}$")
MAX_RUNS = 20


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message
        super().__init__(message)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class ArtifactService:
    """Cache successful verification by local file stat signature, invalidate on changes.

    Trusted local data directory only; API never accepts arbitrary filesystem paths.
    Files are checked via the original phase verifiers, not merely manifest labels.
    """
    def __init__(self, root: Path, runs_dir: Path | None = None):
        self.root = root.resolve()
        self.configs = self.root/"configs"
        self.processed = self.root/"data"/"processed"
        self.ranking = self.processed/"opportunities"/"ranking-v1"
        self.features = self.processed/"features-v1"
        self.world = self.root/"data"/"synthetic"/"world-v1"
        self.scout = self.processed/"events"/"scout-v1"
        self.explanations = self.root/EXPLANATION_FILE
        self.runs = runs_dir or self.processed/"dashboard"/"runs"
        if not self.runs.is_absolute():
            self.runs = self.root/self.runs
        self.safe(self.runs)
        self._cache = {}
        self._verification_lock = RLock()
        self._plan_lock = Lock()

    def safe(self, path: Path) -> Path:
        # Resolve containment before any read/write. Local filesystem remains trusted.
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise ServiceError(409, "Artifact location is outside the configured workspace.")
        return resolved

    def stamp(self, paths):
        result = []
        for path in paths:
            p = self.safe(path)
            try:
                st = p.stat()
                if not p.is_file():
                    raise FileNotFoundError(p)
            except FileNotFoundError as exc:
                raise ServiceError(404, "Required artifact is missing. Generate it with the CLI first.") from exc
            result.append((str(p), st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino))
        return tuple(result)

    def verified(self, key, paths, load):
        with self._verification_lock:
            before = self.stamp(paths)
            saved = self._cache.get(key)
            if saved is not None and saved[0] == before:
                return saved[1]
            self._cache.pop(key, None)
            try:
                value = load()
                if self.stamp(paths) != before:
                    raise ServiceError(409, "Artifacts changed during verification. Retry after generation finishes.")
            except ServiceError:
                raise
            except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
                LOG.warning("Artifact verification rejected (%s)", type(exc).__name__)
                raise ServiceError(409, "Artifact integrity or source reconciliation failed.") from exc
            self._cache[key] = (before, value)
            # At most one ranking, bounded replay entries, and recent plan views.
            if len(self._cache) > MAX_RUNS + 7:
                oldest = next(k for k in self._cache if k != "ranking" and k != key)
                self._cache.pop(oldest, None)
            return value

    def ranking_paths(self):
        return [self.ranking/"ranking_manifest.json", *(self.ranking/n for n in RANK_FILES)]

    def ranking_index(self):
        def load():
            check = verify_ranking(self.ranking)
            manifest = read_json(self.ranking/"ranking_manifest.json")
            if (check["ranking_id"] != manifest["ranking_id"] or manifest["provenance"] != "synthetic_not_tbo"
                    or manifest["source_split"] != "test"):
                raise ValueError("ranking source scope mismatch")
            groups, history, by_id = defaultdict(list), defaultdict(list), {}
            nullable = {"route", "rate_plan", "rank", "expected_incremental_profit",
                        "expected_incremental_roi", "loss_weight", "risk_adjusted_roi", "median_sell_through"}
            for row in read_rows(self.ranking/"opportunities.csv.gz"):
                view = OpportunityRow.model_validate({k: (row[k] or None) if k in nullable else row[k]
                                                       for k in OpportunityRow.model_fields})
                if (view.row_id in by_id or row["currency"] != manifest["currency"]
                        or row["provenance"] != manifest["provenance"]):
                    raise ValueError("row lineage mismatch")
                day = date.fromisoformat(view.observed_at[:10])
                groups[day].append(view)
                history[(view.product_id, view.service_date)].append(view)
                by_id[view.row_id] = view
            if len(by_id) != manifest["candidate_count"]:
                raise ValueError("ranking row count mismatch")
            return manifest, dict(groups), dict(history), by_id
        return self.verified("ranking", self.ranking_paths(), load)

    def config(self, profile="balanced"):
        try:
            return load_config(self.safe(self.configs/"default.yaml"),
                               self.safe(self.configs/"risk_profiles"/f"{profile}.yaml"))
        except (OSError, ValueError, KeyError) as exc:
            raise ServiceError(503, "Planning policy configuration is unavailable.") from exc

    def locate_plan(self, run_id):
        if run_id == "default":
            return (self.processed/"plans"/"plan-v1", self.processed/"playbooks"/"playbook-v1")
        if not RUN_PATTERN.fullmatch(run_id):
            raise ServiceError(404, "Unknown plan.")
        base = self.safe(self.runs/run_id)
        return base/"plan", base/"playbook"

    def saved_runs(self):
        directory = self.safe(self.runs)
        if not directory.is_dir():
            return []
        return sorted((p.name for p in directory.iterdir()
                       if RUN_PATTERN.fullmatch(p.name) and p.is_dir()
                       and (p/"playbook"/"playbook_manifest.json").is_file()),
                      key=lambda n: (directory/n).stat().st_mtime_ns, reverse=True)[:MAX_RUNS]

    def status(self):
        config = self.config()
        try:
            manifest, groups, _, _ = self.ranking_index()
            ranking = {"available": True, "ranking_id": manifest["ranking_id"],
                       "currency": manifest["currency"], "candidates": manifest["candidate_count"],
                       "qualified": manifest["qualified_count"], "cutoffs": [d.isoformat() for d in sorted(groups)],
                       "cities": sorted({r.city for rows in groups.values() for r in rows}),
                       "profile": manifest["risk_profile"]["profile"]}
        except ServiceError as exc:
            ranking = {"available": False, "message": exc.message, "cutoffs": [], "cities": []}
        configuration_ready = True
        try:
            load_opportunity_settings(self.safe(self.configs/"opportunity.yaml"))
            load_backtest_settings(self.safe(self.configs/"backtest.yaml"))
            load_optimizer_settings(self.safe(self.configs/"optimizer.yaml"))
            load_playbook_settings(self.safe(self.configs/"playbook.yaml"))
        except (OSError, ValueError, KeyError):
            configuration_ready = False
        ready = ranking["available"] and configuration_ready and ranking.get("currency") == config.budget.currency
        p, pb = self.locate_plan("default")
        return {"status": "ready" if ready else "artifacts_unavailable",
                "versioned_api": "/api/v1", "planner_available": ready, "configuration_ready": configuration_ready,
                "provenance": "synthetic_not_tbo", "execution_authorized": False,
                "default_budget": str(config.budget.amount), "currency": config.budget.currency,
                "profiles": {n: str(self.config(n).risk.stop_loss_pct_of_budget)
                             for n in ("conservative", "balanced", "aggressive")},
                "ranking": ranking, "default_plan_present": (p/"plan_manifest.json").is_file()
                and (pb/"playbook_manifest.json").is_file(),
                "saved_runs": self.saved_runs(),
                "event_scout_present": (self.scout/"scout_manifest.json").is_file(),
                "live_feed_present": (self.root/DB_RELATIVE).is_file(),
                "replays": [{"id": k, "label": label,
                             "present": (self.processed/"replays"/dirname/"replay_manifest.json").is_file()}
                            for k,(dirname,label) in REPLAYS.items()]}

    def opportunities(self, day, product_type, city, disposition, offset, limit):
        manifest, groups, _, _ = self.ranking_index()
        if day not in groups:
            raise ServiceError(404, "No forecast snapshot at that cutoff.")
        rows = [r for r in groups[day]
                if (product_type == "all" or r.product_type == product_type)
                and (not city or r.city == city)
                and (disposition == "all" or r.qualified == (disposition == "qualified"))]
        return OpportunityPage(ranking_id=manifest["ranking_id"], currency=manifest["currency"],
                               ranking_profile=manifest["risk_profile"]["profile"], as_of=day,
                               total=len(rows), offset=offset, limit=limit, rows=rows[offset:offset+limit])

    def forecast(self, row_id):
        manifest, _, history, by_id = self.ranking_index()
        selected = by_id.get(row_id)
        if selected is None:
            raise ServiceError(404, "Unknown forecast row.")
        prior = [r for r in history[(selected.product_id, selected.service_date)]
                 if r.observed_at <= selected.observed_at]
        return ForecastView(ranking_id=manifest["ranking_id"], currency=manifest["currency"],
                            selected=selected, history=sorted(prior, key=lambda r:r.observed_at))

    def opportunity_explanation(self, row_id):
        manifest, _, _, by_id = self.ranking_index()
        row = by_id.get(row_id)
        if row is None:
            raise ServiceError(404, "Unknown forecast row.")
        attribution = None
        if self.explanations.exists():
            _, entries = self.verified("explanations", [self.explanations, *self.ranking_paths()],
                                       lambda: verify_payload(self.explanations, manifest, by_id))
            attribution = entries.get(row_id)
        try:
            return explain_opportunity(row, manifest, attribution)
        except (ValueError, KeyError, ArithmeticError) as exc:
            raise ServiceError(409, "Explanation could not reconcile recorded decision data.") from exc

    def plan(self, run_id):
        plan, pb = self.locate_plan(run_id)
        paths = [plan/"plan_manifest.json", *(plan/n for n in PLAN_FILES),
                 pb/"playbook_manifest.json", *(pb/n for n in PLAYBOOK_FILES), *self.ranking_paths()]

        def load():
            manifest, _, _, _ = self.ranking_index()
            checked = verify_playbook(pb, plan)
            pm = read_json(plan/"plan_manifest.json")
            if pm["ranking_id"] != manifest["ranking_id"]:
                raise ValueError("plan is not derived from active ranking")
            doc = PlaybookDocument.model_validate_json((pb/"playbook.json").read_text(encoding="utf-8"))
            recorded = [p for p in read_json(plan/"plans.json") if Decimal(p["budget"]) == doc.budget]
            if len(recorded) != 1:
                raise ValueError("playbook budget mismatch")
            return PlanView(run_id=run_id, plan_id=checked["plan_id"], playbook_id=checked["playbook_id"],
                            solver_status=recorded[0]["solver_status"],
                            greedy_expected_incremental_profit=recorded[0]["greedy"]["expected_incremental_profit"],
                            playbook=doc, download_url=f"/api/v1/plans/{run_id}/playbook.pdf",
                            explanation=explain_portfolio(doc))
        return self.verified(f"plan:{run_id}", paths, load)

    def generate(self, req: PlanRequest):
        # Single expensive solve at a time; bounded persistent runs, no silent eviction.
        if not self._plan_lock.acquire(blocking=False):
            raise ServiceError(429, "Another simulation is running. Retry when it finishes.")
        staging = None
        try:
            manifest, groups, _, _ = self.ranking_index()
            if req.as_of not in groups:
                raise ServiceError(404, "Choose an available decision cutoff.")
            config = with_budget(self.config(req.risk_profile), req.budget)
            if manifest["currency"] != config.budget.currency:
                raise ServiceError(409, "Configuration and ranking currency differ.")
            root = self.safe(self.runs)
            root.mkdir(parents=True, exist_ok=True)
            if len([p for p in root.iterdir() if RUN_PATTERN.fullmatch(p.name)]) >= MAX_RUNS:
                raise ServiceError(409, "Saved plan limit reached (20). Archive older runs locally before proceeding.")
            run_id = uuid4().hex
            staging = Path(tempfile.mkdtemp(prefix=".pending-", dir=root))
            run_plan(self.ranking, staging/"plan", config,
                     load_opportunity_settings(self.configs/"opportunity.yaml"),
                     load_backtest_settings(self.configs/"backtest.yaml"),
                     load_optimizer_settings(self.configs/"optimizer.yaml"), as_of=req.as_of)
            published = publish_playbook(staging/"plan", staging/"playbook",
                                         load_playbook_settings(self.configs/"playbook.yaml"))
            if published["execution_authorized"] is not False:
                raise ValueError("unexpected execution authority")
            # Confirm source did not change during solve.
            active, _, _, _ = self.ranking_index()
            if active["ranking_id"] != manifest["ranking_id"]:
                raise ServiceError(409, "Ranking changed during optimization. Retry.")
            staging.rename(root/run_id)
            staging = None
            return self.plan(run_id)
        except ServiceError:
            raise
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as exc:
            LOG.warning("Simulation rejected (%s)", type(exc).__name__)
            raise ServiceError(409, "Plan generation or verification failed; check local configuration and artifacts.") from exc
        finally:
            if staging is not None:
                shutil.rmtree(staging, ignore_errors=True)
            self._plan_lock.release()

    def pdf(self, run_id):
        self.plan(run_id)
        _, pb = self.locate_plan(run_id)
        return self.safe(pb/"playbook.pdf")

    def live_signals(self, city, provider, offset, limit):
        try:
            settings=load_live_settings(self.safe(self.configs/"live_events.yaml"))
        except (OSError,ValueError):
            raise ServiceError(503,"Local live-feed configuration unavailable.") from None
        if city and city not in settings.cities:
            raise ServiceError(404,"Unknown live-feed market.")
        try:
            return latest_live_feed(self.safe(self.root/DB_RELATIVE),settings,
                                    city=city,provider=provider,offset=offset,limit=limit)
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
            raise ServiceError(409,"Live-feed database or snapshot verification failed.") from None

    def events(self, day):
        # Hash all fixed world files for consistency; reconstruct only events,
        # catalogue and ranking. No label/settlement data is parsed by the scout.
        paths = [self.scout/"scout_manifest.json", *(self.scout/n for n in SCOUT_FILES),
                 *self.ranking_paths(), self.world/"manifest.json",
                 *(self.world/n for n in WORLD_FILES)]

        def load():
            receipt, snapshots = verify_scout(self.scout, self.world, self.ranking)
            return receipt, snapshots

        receipt, snapshots = self.verified("event-scout", paths, load)
        if day.isoformat() not in snapshots:
            raise ServiceError(404, "No event watchlist at that cutoff.")
        return EventView(scout_id=receipt["scout_id"], ranking_id=receipt["ranking_id"],
                         dataset_id=receipt["dataset_id"], **snapshots[day.isoformat()])

    def replay(self, scenario):
        path = self.processed/"replays"/REPLAYS[scenario][0]
        paths = [path/"replay_manifest.json", *(path/n for n in REPLAY_FILES),
                 *self.ranking_paths(), self.features/"feature_manifest.json",
                 self.features/"features.csv.gz", self.features/"labels.csv.gz"]

        def load():
            receipt = verify_replay(path, self.ranking, self.features)
            if not receipt["semantic_reconciled"]:
                raise ValueError("unverified replay")
            return ReplayView(scenario=scenario, replay_id=receipt["replay_id"],
                              summary=read_json(path/"summary.json"), daily=read_csv(path/"daily.csv"),
                              trades=read_csv(path/"trades.csv"),
                              events=[json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()])
        return self.verified(f"replay:{scenario}", paths, load)
