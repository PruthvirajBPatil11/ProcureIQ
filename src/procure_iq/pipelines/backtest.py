"""One-command verified backtest and evidence export."""

from dataclasses import asdict
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from decimal import Decimal

from procure_iq.core.config import AppConfig
from procure_iq.data.sources.priors import hash_file
from procure_iq.simulate.engine import run_policy
from procure_iq.simulate.market import prepare_market
from procure_iq.simulate.metrics import summarize
from procure_iq.simulate.settings import BacktestSettings


def jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(type(value).__name__)


def export_rows(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run_backtest(
    dataset: Path, output: Path, config: AppConfig, settings: BacktestSettings,
) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".backtest-", dir=output.parent))
    try:
        market = prepare_market(dataset, config, settings)
        metrics, daily_rows, trade_rows = [], [], []
        for name in settings.policies:
            run = run_policy(market, config, settings, name)
            metrics.append(summarize(run, config.budget.amount))
            for day in run.daily:
                daily_rows.append({"policy": name, **asdict(day)})
            for trade in run.trades:
                c = trade.position.candidate
                trade_rows.append({
                    "policy": name, "product_id": c.key.product_id,
                    "product_type": c.product_type, "city": c.city,
                    "service_date": c.key.service_date, "decision_at": c.decision_at.isoformat(),
                    "comparison_service_date": c.history_service_date,
                    "history_available_at": c.history_available_at.isoformat(),
                    "known_event_ids": c.event_ids, "decision_confirmed": c.confirmed,
                    "comparison_net_increment": c.history_net_increment,
                    "market_quote": c.market_quote, "supplier_quote": c.supplier_quote,
                    "unit_cost": c.unit_cost, "financed_unit_cost": c.financed_unit_cost,
                    "min_lot": c.min_lot, "max_units": c.max_units,
                    "bought_units": trade.position.units, "sold_units": trade.sold_units,
                    "unsold_units": trade.unsold_units,
                    "committed_capital": trade.position.committed_capital,
                    "acquisition_cost": trade.position.acquisition_cost,
                    "revenue": trade.sale_revenue, "salvage_revenue": trade.salvage_revenue,
                    "financing_cost": trade.financing_cost,
                    "foregone_commission": trade.foregone_commission,
                    "standalone_profit": trade.profit, "incremental_profit": trade.incremental_profit,
                    "reason": trade.position.reason,
                })
        baseline = next(row for row in metrics if row["policy"] == "no_prebuy")
        if any(row["baseline_commission"] != baseline["baseline_commission"] for row in metrics):
            raise ValueError("policies did not receive identical baseline economics")
        oracle = next((row for row in metrics if row["policy"] == "oracle_reference"), None)
        for row in metrics:
            row["signed_gap_vs_hindsight_greedy"] = (
                str(Decimal(oracle["incremental_profit"]) - Decimal(row["incremental_profit"]))
                if oracle is not None else None
            )
        export_rows(staging / "daily.csv", daily_rows, [
            "policy", "day", "baseline_commission", "realized_incremental_profit",
            "cumulative_incremental_profit", "deployed_capital", "active_positions",
            "equity_drawdown",
        ])
        trade_fields = [
            "policy", "product_id", "product_type", "city", "service_date", "decision_at",
            "comparison_service_date", "history_available_at", "known_event_ids",
            "decision_confirmed", "comparison_net_increment", "market_quote", "supplier_quote",
            "unit_cost", "financed_unit_cost", "min_lot", "max_units", "bought_units",
            "sold_units", "unsold_units", "committed_capital", "acquisition_cost",
            "revenue", "salvage_revenue", "financing_cost", "foregone_commission",
            "standalone_profit", "incremental_profit", "reason",
        ]
        export_rows(staging / "trades.csv", trade_rows, trade_fields)
        metrics_rows = [{**row, "constraint_events": json.dumps(row["constraint_events"],
                                                                sort_keys=True)} for row in metrics]
        export_rows(staging / "metrics.csv", metrics_rows, list(metrics_rows[0]))
        manifest = {
            "status": "completed", "schema_version": 1, "provenance": "synthetic_not_tbo",
            "dataset_id": market.dataset_id, "config_hash": config.fingerprint,
            "currency": market.currency, "budget": str(config.budget.amount),
            "evaluation_start": market.service_start.isoformat(),
            "evaluation_end_inclusive": market.service_end.isoformat(),
            "candidate_count": len(market.outcomes),
            "settings": settings.model_dump(mode="json"),
            "stop_loss_policy_target": str(config.stop_loss_amount),
            "stop_loss_enforced": False,
            "notes": [
                "Synthetic contribution proxy; not a real financial ledger or actual performance.",
                "Pre-buy measured incrementally versus equal addressable commission revenue.",
                "Hindsight reference is greedy and clairvoyant, not an optimal upper bound.",
                "Drawdown is realized incremental P&L, not mark-to-market or CVaR.",
                "No stop-loss execution, learned model, or optimized strategy yet.",
            ],
            "metrics": metrics,
            "files": {name: {"sha256": hash_file(staging / name),
                             "bytes": (staging / name).stat().st_size}
                      for name in ("metrics.csv", "daily.csv", "trades.csv")},
        }
        manifest["run_id"] = hashlib.sha256(json.dumps(
            manifest, default=jsonable, sort_keys=True, separators=(",", ":")
        ).encode()).hexdigest()
        (staging / "backtest.json").write_text(
            json.dumps(manifest, indent=2, default=jsonable) + "\n", encoding="utf-8"
        )
        staging.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_backtest(output: Path) -> dict:
    """Reject altered manifest or report files. Integrity, not cryptographic authenticity."""
    manifest = json.loads((output / "backtest.json").read_text(encoding="utf-8"))
    run_id = manifest.pop("run_id")
    actual = hashlib.sha256(json.dumps(
        manifest, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()
    if actual != run_id:
        raise ValueError("backtest manifest fingerprint mismatch")
    if set(manifest["files"]) != {"metrics.csv", "daily.csv", "trades.csv"}:
        raise ValueError("unexpected backtest report file set")
    for name, info in manifest["files"].items():
        path = output / name
        if path.stat().st_size != info["bytes"] or hash_file(path) != info["sha256"]:
            raise ValueError(f"backtest report integrity mismatch: {name}")
    return {"status": "verified", "run_id": run_id, "files": len(manifest["files"])}
