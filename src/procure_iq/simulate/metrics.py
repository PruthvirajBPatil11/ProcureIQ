"""Interpretable metrics with explicit denominators and hindsight reference caveat."""

from decimal import Decimal

from procure_iq.simulate.contracts import ZERO, cents
from procure_iq.simulate.engine import PolicyRun


def ratio(num: Decimal | int, den: Decimal | int) -> str | None:
    if not den:
        return None
    return str((Decimal(num) / Decimal(den)).quantize(Decimal("0.0001")))


def summarize(run: PolicyRun, budget: Decimal) -> dict:
    trades, daily = run.trades, run.daily
    baseline = sum((row.baseline_commission for row in daily), ZERO)
    cost = sum((s.position.acquisition_cost for s in trades), ZERO)
    sold = sum(s.sold_units for s in trades)
    unsold = sum(s.unsold_units for s in trades)
    gross = sum((s.profit for s in trades), ZERO)
    foregone = sum((s.foregone_commission for s in trades), ZERO)
    incremental = sum((s.incremental_profit for s in trades), ZERO)
    max_committed = max((row.deployed_capital for row in daily), default=ZERO)
    drawdown = max((row.equity_drawdown for row in daily), default=ZERO)
    return {
        "policy": run.name,
        "is_hindsight_reference": run.name == "oracle_reference",
        "baseline_commission": str(cents(baseline)),
        "total_contribution": str(cents(baseline + incremental)),
        "incremental_profit": str(cents(incremental)),
        "standalone_prebuy_profit": str(cents(gross)),
        "foregone_commission": str(cents(foregone)),
        "cumulative_acquisition_cost": str(cents(cost)),
        "financing_cost": str(cents(sum((s.financing_cost for s in trades), ZERO))),
        "unsold_acquisition_cost": str(cents(sum(
            (s.position.candidate.unit_cost * s.unsold_units for s in trades), ZERO))),
        "salvage_revenue": str(cents(sum((s.salvage_revenue for s in trades), ZERO))),
        "positions": len(trades), "bought_units": sold + unsold,
        "sold_units": sold, "unsold_units": unsold,
        "sell_through": ratio(sold, sold + unsold),
        "incremental_roi_on_cumulative_spend": ratio(incremental, cost),
        "max_committed_capital": str(cents(max_committed)),
        "peak_budget_utilization": ratio(max_committed, budget),
        "max_active_positions": max((r.active_positions for r in daily), default=0),
        "max_realized_incremental_drawdown": str(cents(drawdown)),
        "worst_realized_incremental_day": str(cents(min(
            (r.realized_incremental_profit for r in daily), default=ZERO))),
        "profitable_positions": sum(s.incremental_profit > ZERO for s in trades),
        "losing_positions": sum(s.incremental_profit < ZERO for s in trades),
        "constraint_events": run.rejected,
    }
