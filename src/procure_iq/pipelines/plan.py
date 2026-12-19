"""Snapshot-based allocation, reproducible budget sweeps and exact report verification."""
from collections import Counter
import csv
from datetime import date, datetime
from decimal import Decimal
import json
from math import isfinite
from pathlib import Path
import shutil
import tempfile
from typing import Callable

import scipy

from procure_iq.core.config import AppConfig
from procure_iq.data.simulator.storage import json_digest
from procure_iq.data.sources.priors import hash_file
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity, validate_pair
from procure_iq.opportunity.scoring import score_opportunity
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.optimize.budget_sweep import sweep
from procure_iq.optimize.constraints import Candidate, Choice, Portfolio, audit, choices_for
from procure_iq.optimize.cvar_milp import Solution, solve
from procure_iq.optimize.price_ceiling import price_ceiling
from procure_iq.optimize.scenarios import Regime, market_regimes, mean
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.pipelines.rank import verify_ranking
from procure_iq.risk.stop_loss import stop_loss_report
from procure_iq.simulate.market import read_rows
from procure_iq.simulate.settings import BacktestSettings

ARTIFACTS = ("snapshot.json", "plans.json", "budget_summary.csv")
Pair = tuple[ObservedOpportunity, ForecastPoint]
SUMMARY_FIELDS = (
    "budget", "currency", "risk_profile", "positions", "capital_used", "unspent_capital",
    "expected_incremental_profit", "worst_regime_profit", "modeled_cvar_loss",
    "stop_loss_target", "objective", "greedy_expected_incremental_profit",
    "greedy_objective", "marginal_expected_profit_per_budget_dollar", "solver_status",
)


def load_snapshot(ranking: Path, as_of: date | None, currency: str) -> tuple[dict, list[Pair]]:
    verified = verify_ranking(ranking)
    m = json.loads((ranking/"ranking_manifest.json").read_text(encoding="utf-8"))
    if (m["ranking_id"] != verified["ranking_id"] or m["currency"] != currency or
            m["provenance"] != "synthetic_not_tbo" or m["source_split"] != "test" or
            m["decision_scope"] != "independent_utc_cutoff_snapshots"):
        raise ValueError("ranking lineage, currency or scope mismatch")
    selected = as_of or datetime.fromisoformat(m["first_cutoff"]).date()
    pairs = []
    for row in read_rows(ranking/"opportunities.csv.gz"):
        if datetime.fromisoformat(row["observed_at"]).date() != selected:
            continue
        if row["provenance"] != "synthetic_not_tbo" or row["mode"] != "pre_buy":
            raise ValueError("unsupported ranking record")
        raw = {k: row[k] for k in ObservedOpportunity.model_fields}
        for k in ("route", "rate_plan", "departure_hour", "pace_vs_prior_year_ratio"):
            raw[k] = raw[k] or None
        obs = ObservedOpportunity.model_validate(raw)
        fc = ForecastPoint.model_validate({k: row[k] for k in ForecastPoint.model_fields})
        pairs.append((obs, fc))
    return m, validate_snapshot(pairs, currency)


def validate_snapshot(pairs: list[Pair], currency: str) -> list[Pair]:
    if not pairs:
        raise ValueError("no verified ranking snapshot for requested date")
    if len({o.observed_at for o, _ in pairs}) != 1:
        raise ValueError("snapshot must have exactly one timestamp")
    if len({(o.product_id, o.service_date) for o, _ in pairs}) != len(pairs):
        raise ValueError("duplicate product/service-date in snapshot")
    for o, f in pairs:
        validate_pair(o, f)
        if o.currency != currency or not o.city or not o.supplier:
            raise ValueError("snapshot currency or group identity mismatch")
    return sorted(pairs, key=lambda p: p[0].row_id)


def build_options(pairs: list[Pair], config: AppConfig, screening: OpportunitySettings,
                  economics: BacktestSettings, regimes: tuple[Regime, ...]):
    """Re-screen every observed candidate at the current budget and risk profile."""
    options = []
    status = Counter()
    for o, f in pairs:
        score = score_opportunity(o, f, config, economics, screening)
        if score.reasons:
            status["screened_out"] += 1
            continue
        status["qualified_minimum_lot"] += 1
        sizes = choices_for(Candidate(o, score), regimes, economics, config, screening,
                            f.cancellation_share)
        if sizes:
            status["candidates_with_options"] += 1
            options.extend(sizes)
    return options, dict(status)


def portfolio_record(metrics: Portfolio, config: AppConfig, choices: list[Choice],
                     regimes: tuple[Regime, ...]) -> dict:
    capital_by_type = Counter()
    for c in choices:
        capital_by_type[c.candidate.observation.product_type] += c.capital
    return {
        "positions": len(choices), "units": sum(c.units for c in choices),
        "capital_used": str(metrics.capital), "unspent_capital": str(config.budget.amount-metrics.capital),
        "capital_by_type": {k: str(capital_by_type[k]) for k in ("hotel", "flight")},
        "expected_incremental_profit": str(metrics.expected_profit),
        "worst_regime_profit": str(metrics.worst_profit),
        "modeled_cvar_loss": str(metrics.cvar), "objective": str(metrics.objective),
        "regime_profits": {r.name: str(p) for r, p in zip(regimes, metrics.profits, strict=True)},
        "exposures": {f"{k[0]}:{k[1]}": str(v) for k, v in sorted(metrics.exposures.items())},
        "stop_loss": stop_loss_report(config, metrics.cvar),
    }


def position_record(choice: Choice, config: AppConfig, screening: OpportunitySettings,
                    economics: BacktestSettings, regimes: tuple[Regime, ...]) -> dict:
    o, s = choice.candidate.observation, choice.candidate.score
    ceiling = price_ceiling(choice, config, screening, economics, regimes)
    return {"row_id": o.row_id, "product_id": o.product_id, "service_date": str(o.service_date),
            "observed_at": o.observed_at.isoformat(), "product_type": o.product_type,
            "city": o.city, "supplier": o.supplier, "route": o.route, "rate_plan": o.rate_plan,
            "departure_hour": o.departure_hour, "lead_days": o.lead_days, "mode": "pre_buy",
            "units": choice.units, "min_lot": s.min_lot, "remaining_capacity": o.remaining_capacity,
            "unit_cost": str(s.unit_cost), "financed_unit_cost": str(s.financed_unit_cost),
            "capital": str(choice.capital), "salvage_per_unit": str(s.salvage_per_unit),
            "acquisition_price_ceiling": str(ceiling) if ceiling is not None else None,
            "expected_incremental_profit": str(choice.expected_profit),
            "expected_sell_through": str(mean(tuple(Decimal(v) for v in choice.sold), regimes)/choice.units),
            "regime_profits": {r.name: str(p) for r, p in zip(regimes, choice.profits, strict=True)}}


def result_record(result: Solution, options: list[Choice], counts: dict, config: AppConfig,
                  screening: OpportunitySettings, economics: BacktestSettings,
                  regimes: tuple[Regime, ...], settings: OptimizerSettings) -> dict:
    # Reconstruct the same feasible greedy comparison from its chosen sizes.
    from procure_iq.optimize.greedy import greedy_allocate

    greedy = greedy_allocate(options, config, settings, regimes)
    chosen = sorted(result.choices, key=lambda c: c.candidate.observation.row_id)
    return {"budget": str(config.budget.amount), "currency": config.budget.currency,
            "risk_profile": config.risk.profile, "config_hash": config.fingerprint,
            "candidate_counts": counts, "option_count": result.option_count,
            "solver_status": result.status, "solver_gap": result.solver_gap,
            "portfolio": portfolio_record(result.metrics, config, chosen, regimes),
            "greedy": portfolio_record(result.greedy, config, greedy, regimes),
            "positions": [position_record(c, config, screening, economics, regimes) for c in chosen],
            "greedy_positions": sorted(
                ({"row_id": c.candidate.observation.row_id, "units": c.units} for c in greedy),
                key=lambda r: r["row_id"],
            )}


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")


def summary_row(plan: dict) -> dict:
    p, g = plan["portfolio"], plan["greedy"]
    return {**{k: plan[k] for k in ("budget", "currency", "risk_profile", "solver_status",
                                    "marginal_expected_profit_per_budget_dollar")},
            **{k: p[k] for k in ("positions", "capital_used", "unspent_capital",
                                 "expected_incremental_profit", "worst_regime_profit",
                                 "modeled_cvar_loss", "objective")},
            "stop_loss_target": p["stop_loss"]["target"],
            "greedy_expected_incremental_profit": g["expected_incremental_profit"],
            "greedy_objective": g["objective"]}


def run_plan(ranking: Path, output: Path, config: AppConfig, screening: OpportunitySettings,
             economics: BacktestSettings, settings: OptimizerSettings, *, as_of: date | None = None,
             budget_sweep: bool = False, progress: Callable[[str], None] = lambda _: None) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    if config.optimize.method != "cvar_milp":
        raise ValueError("unsupported optimizer method")
    source, pairs = load_snapshot(ranking, as_of, config.budget.currency)
    regimes = market_regimes(screening, config.optimize.scenarios)
    results = {}

    def solve_at(active):
        progress(f"Solving snapshot {pairs[0][0].observed_at.date()} with budget {active.budget.amount}")
        options, counts = build_options(pairs, active, screening, economics, regimes)
        result = solve(options, active, settings, regimes)
        results[active.budget.amount] = result_record(
            result, options, counts, active, screening, economics, regimes, settings)
        return result

    if budget_sweep:
        for multiplier, active, _, marginal in sweep(config, settings, solve_at):
            results[active.budget.amount].update(
                multiplier=str(multiplier),
                marginal_expected_profit_per_budget_dollar=str(marginal) if marginal is not None else None)
    else:
        solve_at(config)
        results[config.budget.amount].update(multiplier="1",
                                             marginal_expected_profit_per_budget_dollar=None)
    plans = list(results.values())
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".plan-", dir=output.parent))
    try:
        write_json(temp/"snapshot.json", [{"observation": o.model_dump(mode="json"),
                                          "forecast": f.model_dump(mode="json")} for o, f in pairs])
        write_json(temp/"plans.json", plans)
        with (temp/"budget_summary.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(summary_row(p) for p in plans)
        manifest = {
            "status": "completed", "schema_version": 1, "provenance": "synthetic_not_tbo",
            "decision_scope": "one_independent_cutoff_no_existing_positions",
            "ranking_id": source["ranking_id"], "forecast_id": source["forecast_id"],
            "feature_set_id": source["feature_set_id"], "dataset_id": source["dataset_id"],
            "observed_at": pairs[0][0].observed_at.isoformat(), "snapshot_rows": len(pairs),
            "config": config.model_dump(mode="json"), "config_hash": config.fingerprint,
            "screening": screening.model_dump(mode="json"), "economics": economics.model_dump(mode="json"),
            "optimizer_settings": settings.model_dump(mode="json"), "solver": f"scipy-{scipy.__version__}/HiGHS",
            "scenario_count": config.optimize.scenarios,
            "regimes": [{"name": r.name, "count": r.count} for r in regimes],
            "budget_sweep": budget_sweep, "plan_count": len(plans),
            "live_stop_loss_enforced": False,
            "files": {name: {"bytes": (temp/name).stat().st_size, "sha256": hash_file(temp/name)}
                      for name in ARTIFACTS},
            "limitations": [
                "common demand and price quantile regimes across all positions; illustrative weights, not calibrated joint probabilities",
                "shared budget and exposure caps apply only to this cutoff, not a replayed inventory book",
                "static modeled CVaR constraint on nonnegative incremental loss; no guarantee of maximum realized loss",
                "price ceiling meets standalone expected contribution and ROI hurdles, not a permission to pay a higher price",
                "integer-budget finite differences, not LP shadow prices; no monotonic profit guarantee under risk objectives",
            ],
        }
        manifest["plan_id"] = json_digest(manifest)
        write_json(temp/"plan_manifest.json", manifest)
        verify_plan(temp)
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def verify_plan(output: Path) -> dict:
    """Check file identities and recompute every recorded amount/constraint without solving."""
    from procure_iq.optimize.budget_sweep import with_budget
    from procure_iq.optimize.greedy import greedy_allocate
    from procure_iq.simulate.contracts import cents

    m = json.loads((output/"plan_manifest.json").read_text(encoding="utf-8"))
    ident = m.pop("plan_id")
    if (json_digest(m) != ident or set(m["files"]) != set(ARTIFACTS)
            or m["schema_version"] != 1 or m["provenance"] != "synthetic_not_tbo"
            or m["decision_scope"] != "one_independent_cutoff_no_existing_positions"
            or m["live_stop_loss_enforced"] is not False):
        raise ValueError("plan manifest fingerprint or schema mismatch")
    for name, info in m["files"].items():
        path = output/name
        if path.stat().st_size != info["bytes"] or hash_file(path) != info["sha256"]:
            raise ValueError(f"plan artifact integrity mismatch: {name}")
    base = AppConfig.model_validate(m["config"])
    if base.fingerprint != m["config_hash"]:
        raise ValueError("plan configuration fingerprint mismatch")
    screening = OpportunitySettings.model_validate(m["screening"])
    economics = BacktestSettings.model_validate(m["economics"])
    settings = OptimizerSettings.model_validate(m["optimizer_settings"])
    regimes = market_regimes(screening, base.optimize.scenarios)
    if (m["scenario_count"] != base.optimize.scenarios or
            m["regimes"] != [{"name": r.name, "count": r.count} for r in regimes]):
        raise ValueError("plan scenario mismatch")
    pairs = validate_snapshot([
        (ObservedOpportunity.model_validate(r["observation"]), ForecastPoint.model_validate(r["forecast"]))
        for r in json.loads((output/"snapshot.json").read_text(encoding="utf-8"))
    ], base.budget.currency)
    if len(pairs) != m["snapshot_rows"] or pairs[0][0].observed_at.isoformat() != m["observed_at"]:
        raise ValueError("plan snapshot mismatch")
    plans = json.loads((output/"plans.json").read_text(encoding="utf-8"))
    multipliers = settings.budget_multipliers if m["budget_sweep"] else (Decimal(1),)
    if len(plans) != m["plan_count"] or len(plans) != len(multipliers):
        raise ValueError("plan count mismatch")
    prev = None
    for p, multiplier in zip(plans, multipliers, strict=True):
        expected_budget = cents(base.budget.amount * multiplier) if m["budget_sweep"] else base.budget.amount
        active = with_budget(base, expected_budget)
        if Decimal(p["multiplier"]) != multiplier or Decimal(p["budget"]) != expected_budget:
            raise ValueError("plan sweep budget mismatch")
        options, counts = build_options(pairs, active, screening, economics, regimes)
        by_size = {(c.candidate.observation.row_id, c.units): c for c in options}
        chosen = [by_size[(r["row_id"], r["units"])] for r in p["positions"]]
        metrics = audit(chosen, active, settings, regimes)
        greedy = greedy_allocate(options, active, settings, regimes)
        comparator = audit(greedy, active, settings, regimes)
        if metrics.objective < comparator.objective:
            raise ValueError("plan worse than feasible comparator")
        gap = p["solver_gap"]
        if gap is not None and (not isinstance(gap, (float, int)) or not isfinite(gap) or gap < 0):
            raise ValueError("invalid solver gap")
        status = p["solver_status"]
        if status not in ("solver_gap_target_met", "solver_limit_feasible", "no_qualified_options") and not status.startswith("greedy_fallback_"):
            raise ValueError("invalid solver status")
        if (status == "no_qualified_options") != (not options):
            raise ValueError("solver no-options status mismatch")
        if status.startswith("greedy_fallback_") and set((c.candidate.observation.row_id, c.units) for c in chosen) != set((c.candidate.observation.row_id, c.units) for c in greedy):
            raise ValueError("fallback must equal feasible comparator")
        recomputed = result_record(Solution(chosen, metrics, comparator, status, gap, len(options)),
                                   options, counts, active, screening, economics, regimes, settings)
        marginal = ((metrics.expected_profit-prev[1])/(expected_budget-prev[0])) if prev else None
        recomputed.update(multiplier=str(multiplier),
                          marginal_expected_profit_per_budget_dollar=str(marginal) if marginal is not None else None)
        if p != recomputed:
            raise ValueError("plan accounting or position reconciliation mismatch")
        prev = (expected_budget, metrics.expected_profit)
    with (output/"budget_summary.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    expected_rows = [{k: "" if v is None else str(v) for k, v in summary_row(p).items()} for p in plans]
    if rows != expected_rows:
        raise ValueError("plan summary reconciliation mismatch")
    return {"status": "verified", "plan_id": ident, "files": len(ARTIFACTS),
            "plan_count": len(plans), "snapshot_rows": len(pairs), "deep_verified": True,
            "optimality_rechecked": False}


def preview_plan(output: Path, budget: Decimal | None = None) -> dict:
    verify_plan(output)
    plans = json.loads((output/"plans.json").read_text(encoding="utf-8"))
    if budget is None:
        return next(p for p in plans if Decimal(p["multiplier"]) == 1)
    for p in plans:
        if Decimal(p["budget"]) == budget:
            return p
    raise ValueError("no recorded plan for requested budget")
