"""Verified replay inputs, auditable artifacts, semantic journal regeneration."""
from collections import defaultdict
import csv
from datetime import date, datetime, timedelta
from pathlib import Path
import json
import shutil
import tempfile
from typing import Callable

import scipy

from procure_iq.core.config import AppConfig
from procure_iq.data.simulator.storage import json_digest
from procure_iq.data.sources.priors import hash_file
from procure_iq.features.contracts import LabelRow
from procure_iq.features.storage import verify_features
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.pipelines.plan import validate_snapshot, write_json
from procure_iq.pipelines.rank import verify_ranking
from procure_iq.simulate.market import read_rows
from procure_iq.simulate.replay import MaturityFeed, ReplayResult, run_replay, utc
from procure_iq.simulate.replay_settings import ReplaySettings
from procure_iq.simulate.settings import BacktestSettings

ARTIFACTS = ("daily.csv", "trades.csv", "events.jsonl", "summary.json", "decisions.json")
TRADE_FIELDS = ("row_id", "product_id", "product_type", "city", "supplier", "route", "acquired_on",
                "service_date", "units", "sold_units", "unsold_units", "capital", "unit_cost",
                "financed_unit_cost", "sale_price", "sale_revenue", "salvage_revenue", "financing_cost",
                "foregone_commission", "cash_profit", "incremental_profit",
                "forecast_incremental_profit_at_purchase", "stress_applied")


def load_sources(ranking: Path, features: Path, currency: str, *,
                 start: date | None = None, days: int | None = None):
    verified = verify_ranking(ranking)
    f_verified = verify_features(features)
    m = json.loads((ranking/"ranking_manifest.json").read_text(encoding="utf-8"))
    f = json.loads((features/"feature_manifest.json").read_text(encoding="utf-8"))
    if (verified["ranking_id"] != m["ranking_id"] or f_verified["feature_set_id"] != f["feature_set_id"]
            or m["feature_set_id"] != f["feature_set_id"] or m["dataset_id"] != f["dataset_id"]
            or m["split_boundaries"] != f["split_boundaries"] or f["preview_only"]
            or m["candidate_count"] != f["counts_by_split"]["test"]
            or m["currency"] != currency or f["currency"] != currency
            or m["source_split"] != "test" or m["provenance"] != "synthetic_not_tbo"
            or f["provenance"] != "synthetic_not_tbo"
            or m["decision_scope"] != "independent_utc_cutoff_snapshots"):
        raise ValueError("replay source lineage, scope or currency mismatch")
    first, last = datetime.fromisoformat(m["first_cutoff"]).date(), datetime.fromisoformat(m["last_cutoff"]).date()
    start_day = start or first
    if not first <= start_day <= last or (days is not None and days < 1):
        raise ValueError("invalid replay start or day limit")
    all_observations = {}
    groups = defaultdict(list)
    lower, upper = (datetime.fromisoformat(m["split_boundaries"][k]) for k in ("test_start", "end_exclusive"))
    for row in read_rows(ranking/"opportunities.csv.gz"):
        raw = {k: row[k] for k in ObservedOpportunity.model_fields}
        for k in ("route", "rate_plan", "departure_hour", "pace_vs_prior_year_ratio"):
            raw[k] = raw[k] or None
        o = ObservedOpportunity.model_validate(raw)
        fc = ForecastPoint.model_validate({k: row[k] for k in ForecastPoint.model_fields})
        if (row["provenance"] != "synthetic_not_tbo" or row["mode"] != "pre_buy"
                or not lower <= o.observed_at < upper or o.service_date >= upper.date()
                or o.observed_at != utc(o.observed_at.date()) or o.row_id in all_observations):
            raise ValueError("invalid replay observation scope")
        all_observations[o.row_id] = o
        day = o.observed_at.date()
        if day >= start_day:
            groups[day].append((o, fc))
    if not groups or len(all_observations) != m["candidate_count"]:
        raise ValueError("missing replay cohort")
    groups = {day: validate_snapshot(pairs, currency) for day, pairs in sorted(groups.items())}
    if start_day not in groups:
        raise ValueError("start date is not a verified decision cutoff")
    decision_end = min(last, start_day+timedelta(days=days-1)) if days is not None else last
    # Later checkpoints remain available to mark held inventory during run-off, but
    # only eligible purchase rows need maturity labels.
    selected = {o.row_id: o for day, pairs in groups.items() if day <= decision_end for o, _ in pairs}
    labels = {}
    for row in read_rows(features/"labels.csv.gz"):
        if row["row_id"] not in selected:
            continue
        y = LabelRow.model_validate(row | {"future_weighted_market_quote": row["future_weighted_market_quote"] or None})
        o = selected[y.row_id]
        if (y.row_id in labels or y.split != "test" or y.product_id != o.product_id
                or y.service_date != o.service_date or y.observed_at != o.observed_at
                or y.label_available_at != utc(o.service_date)
                or y.final_confirmed > o.capacity
                or y.remaining_net_confirmed != max(0, y.final_confirmed-o.confirmed)):
            raise ValueError("invalid matched maturity label")
        labels[y.row_id] = y
    if set(labels) != set(selected):
        raise ValueError("incomplete replay settlement labels")
    return m, groups, MaturityFeed(labels), decision_end


def decisions_for(result: ReplayResult) -> dict:
    rows = {r["day"]: {"buys": [], "solver_status": r["solver_status"]} for r in result.daily}
    for e in result.events:
        if e["type"] == "virtual_purchase":
            rows[e["day"]]["buys"].append({"row_id": e["row_id"], "units": e["units"]})
    return rows


def records_as_csv(rows, fields):
    return [{k: str(row[k]) for k in fields} for row in rows]


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_result(path: Path, result: ReplayResult) -> None:
    write_csv(path/"daily.csv", result.daily, list(result.daily[0]))
    write_csv(path/"trades.csv", result.trades, TRADE_FIELDS)
    with (path/"events.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for record in result.events:
            handle.write(json.dumps(record, sort_keys=True, allow_nan=False)+"\n")
    write_json(path/"summary.json", result.summary)
    write_json(path/"decisions.json", decisions_for(result))


def run_live_replay(ranking: Path, features: Path, output: Path, config: AppConfig,
                    screening: OpportunitySettings, economics: BacktestSettings,
                    opt: OptimizerSettings, settings: ReplaySettings, *, start: date | None = None,
                    days: int | None = None, policy: str = "milp",
                    progress: Callable[[str], None] = lambda _: None) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    source, snapshots, maturity, decision_end = load_sources(ranking, features, config.budget.currency,
                                              start=start, days=days)
    result = run_replay(snapshots, maturity, config, screening, economics, opt, settings,
                        policy=policy, progress=progress, decision_end=decision_end)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".replay-", dir=output.parent))
    try:
        write_result(temp, result)
        manifest = {"status": "completed", "schema_version": 1, "provenance": "synthetic_not_tbo",
                    "decision_scope": "rolling_utc_simulation", "execution_authorized": False,
                    "ranking_id": source["ranking_id"], "feature_set_id": source["feature_set_id"],
                    "dataset_id": source["dataset_id"], "forecast_id": source["forecast_id"],
                    "policy": policy, "start": str(start) if start else None, "days": days,
                    "config": config.model_dump(mode="json"), "config_hash": config.fingerprint,
                    "screening": screening.model_dump(mode="json"), "economics": economics.model_dump(mode="json"),
                    "optimizer": opt.model_dump(mode="json"), "replay_settings": settings.model_dump(mode="json"),
                    "solver": f"scipy-{scipy.__version__}/HiGHS",
                    "files": {n: {"bytes": (temp/n).stat().st_size, "sha256": hash_file(temp/n)} for n in ARTIFACTS},
                    "limitations": ["synthetic net demand and quote proxies; no actual orders",
                                    "freeze prevents new purchases, but no early liquidation assumed",
                                    "mark uses latest forecast quote for all modeled sales; stale between checkpoints",
                                    "stress applies a demand and price haircut to marks and service-date settlements after onset",
                                    "CVaR common illustrative regimes, not calibrated maximum loss",
                                    "verification checks decision feasibility and journal, not solver optimality"]}
        manifest["replay_id"] = json_digest(manifest)
        write_json(temp/"replay_manifest.json", manifest)
        # Check every recorded decision and regenerate the ledger before publishing.
        verify_records(temp, snapshots, maturity, config, screening, economics, opt, settings, policy, decision_end)
        if output.exists():
            raise FileExistsError(f"output already exists: {output}")
        temp.rename(output)
        return manifest | {"summary": result.summary}
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def verify_records(path, snapshots, maturity, config, screening, economics, opt, settings, policy, decision_end):
    decisions = json.loads((path/"decisions.json").read_text(encoding="utf-8"))
    expected = run_replay(snapshots, maturity, config, screening, economics, opt, settings,
                          policy=policy, decisions=decisions, decision_end=decision_end)
    if (json.loads((path/"summary.json").read_text(encoding="utf-8")) != expected.summary
            or decisions != decisions_for(expected)):
        raise ValueError("replay summary or decision reconciliation mismatch")
    for name, records, fields in (("daily.csv", expected.daily, list(expected.daily[0])),
                                  ("trades.csv", expected.trades, TRADE_FIELDS)):
        with (path/name).open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != list(fields) or list(reader) != records_as_csv(records, fields):
                raise ValueError(f"replay semantic reconciliation mismatch: {name}")
    with (path/"events.jsonl").open(encoding="utf-8") as handle:
        if [json.loads(line) for line in handle] != expected.events:
            raise ValueError("replay events reconciliation mismatch")
    return expected.summary


def verify_replay(path: Path, ranking: Path, features: Path) -> dict:
    m = json.loads((path/"replay_manifest.json").read_text(encoding="utf-8"))
    identity = m.pop("replay_id")
    if (json_digest(m) != identity or set(m["files"]) != set(ARTIFACTS)
            or m["schema_version"] != 1 or m["status"] != "completed"
            or m["provenance"] != "synthetic_not_tbo" or m["decision_scope"] != "rolling_utc_simulation"
            or m["execution_authorized"] is not False):
        raise ValueError("replay manifest identity or scope mismatch")
    for name, entry in m["files"].items():
        artifact = path/name
        if artifact.stat().st_size != entry["bytes"] or hash_file(artifact) != entry["sha256"]:
            raise ValueError(f"replay artifact integrity mismatch: {name}")
    config = AppConfig.model_validate(m["config"])
    if config.fingerprint != m["config_hash"]:
        raise ValueError("replay config hash mismatch")
    source, snapshots, maturity, decision_end = load_sources(ranking, features, config.budget.currency,
                                              start=date.fromisoformat(m["start"]) if m["start"] else None,
                                              days=m["days"])
    if any(source[k] != m[k] for k in ("ranking_id", "feature_set_id", "dataset_id", "forecast_id")):
        raise ValueError("replay source identity mismatch")
    summary = verify_records(path, snapshots, maturity, config, OpportunitySettings.model_validate(m["screening"]),
                             BacktestSettings.model_validate(m["economics"]), OptimizerSettings.model_validate(m["optimizer"]),
                             ReplaySettings.model_validate(m["replay_settings"]), m["policy"], decision_end)
    return {"status": "verified", "replay_id": identity, "files": len(ARTIFACTS),
            "semantic_reconciled": True, "solver_optimality_rechecked": False,
            "days": summary["days"], "purchases": summary["purchases"],
            "freeze_day": summary["freeze_day"], "execution_authorized": False}
