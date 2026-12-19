"""Trace recorded screening thresholds and portfolio constraint headroom, not causal claims."""

from decimal import Decimal, ROUND_FLOOR
from typing import Literal

from pydantic import BaseModel, ConfigDict

from procure_iq.explain.artifact import ExplainedRow
from procure_iq.opportunity.scoring import scenario_profit
from procure_iq.simulate.contracts import cents


class Gate(BaseModel):
    code: str
    metric: str
    actual: Decimal | None
    operator: str
    threshold: Decimal
    status: Literal["passed", "failed", "not_evaluated"]
    unit: str


class Sensitivity(BaseModel):
    scenario: str
    addressable_units: int
    sale_quote: Decimal
    incremental_profit: Decimal


class OpportunityExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_id: str
    ranking_id: str
    currency: str
    qualified: bool
    rank: int | None
    reasons: list[str]
    gates: list[Gate]
    sensitivity: list[Sensitivity]
    attribution_status: Literal["available", "not_generated"]
    attribution: ExplainedRow | None = None
    source: Literal["synthetic_not_tbo"] = "synthetic_not_tbo"
    execution_authorized: Literal[False] = False
    forecasts_modified: Literal[False] = False


def D(value):
    return Decimal(str(value))


def opportunity(row, manifest, attribution=None):
    reasons = [s for s in row.reasons.split(";") if s]
    settings = manifest["ranking_settings"]
    gates = []
    def gate(code, label, value, operator, threshold, unit):
        # The stored reason is authoritative: displayed metrics are rounded and
        # may appear equal to a threshold despite an unrounded failure.
        threshold = D(threshold)
        state = ("not_evaluated" if value is None else "failed" if code in reasons else "passed")
        if value is not None:
            actual = D(value)
            valid = {">=": actual >= threshold, "<=": actual <= threshold,
                     ">": actual > threshold}[operator]
            # Monetary scores use cents; ratio scores use 10 decimals
            # and the input cancellation share is serialized to six decimals.
            tolerance = (Decimal(".005") if unit == "currency" else
                         Decimal(".0000005") if code == "cancellation_share_above_limit" else
                         Decimal(".0000000001") if unit == "fraction" else Decimal(0))
            if valid != (state == "passed") and (tolerance == 0 or abs(actual-threshold) > tolerance):
                raise ValueError("screening status contradicts reported metric")
        gates.append(Gate(code=code, metric=label, actual=value, operator=operator,
                          threshold=threshold, status=state, unit=unit))
    min_lot = row.min_lot
    floor = lambda x: int(x.to_integral_value(rounding=ROUND_FLOOR))
    budget_units = floor(D(manifest["budget"]) / row.financed_unit_cost)
    city_units = floor(D(manifest["budget"]) * D(manifest["max_city_share"]) / row.financed_unit_cost)
    gate("insufficient_capacity", "Remaining capacity", row.remaining_capacity, ">=", min_lot, "units")
    gate("insufficient_budget", "Budget-supported units", budget_units, ">=", min_lot, "units")
    gate("single_city_cap", "City-cap-supported units", city_units, ">=", min_lot, "units")
    gate("outside_planning_horizon", "Lead days", row.lead_days, "<=", manifest["horizon_days"], "days")
    econ = row.evaluated_units > 0
    for code,label,attr,op,key,unit in (
        ("profit_below_hurdle","Expected incremental profit","expected_incremental_profit",">=","min_expected_incremental_profit","currency"),
        ("roi_below_hurdle","Expected incremental ROI","expected_incremental_roi",">=","min_expected_incremental_roi","fraction"),
        ("median_sell_through_below_hurdle","Median sell-through","median_sell_through",">=","min_median_sell_through","fraction"),
        ("loss_weight_above_limit","Modeled loss weight","loss_weight","<=","max_loss_weight","fraction"),
        ("cancellation_share_above_limit","Predicted cancellation share","cancellation_share","<=","max_predicted_cancellation_share","fraction"),
        ("risk_adjusted_roi_below_hurdle","Risk-adjusted ROI","risk_adjusted_roi",">","min_risk_adjusted_roi","fraction"),
    ):
        gate(code,label,getattr(row,attr) if econ else None,op,settings[key],unit)
    if set(reasons) != {g.code for g in gates if g.status == "failed"} or row.qualified != (not reasons):
        raise ValueError("unrecognized or inconsistent screening reason")
    sensitivity = []
    if econ:
        # Isolated central scenario, not a new forecast or a risk probability.
        for name, dm, pm in (("Central case","1","1"),("Price -10%","1",".9"),
                             ("Price +10%","1","1.1"),("Addressable demand -20%",".8","1"),
                             ("Addressable demand +20%","1.2","1"),
                             ("Combined downside",".8",".9")):
            demand = floor(D(row.addressable_p50)*D(dm))
            price = cents(row.sale_p50*D(pm))
            result = scenario_profit(row.evaluated_units,demand,price,row.financed_unit_cost,
                                     row.salvage_per_unit,D(manifest["economics"]["commission_rate"]),D(1))
            sensitivity.append(Sensitivity(scenario=name,addressable_units=demand,sale_quote=price,
                                           incremental_profit=result.incremental_profit))
    return OpportunityExplanation(row_id=row.row_id, ranking_id=manifest["ranking_id"],
                                 currency=manifest["currency"],qualified=row.qualified,rank=row.rank,
                                 reasons=reasons,gates=gates,sensitivity=sensitivity,
                                 attribution_status="available" if attribution else "not_generated",
                                 attribution=attribution)


class Constraint(BaseModel):
    name: str
    used: Decimal
    limit: Decimal
    headroom: Decimal
    unit: str


class PortfolioExplanation(BaseModel):
    plan_id: str
    objective: Decimal
    expected_profit: Decimal
    risk_penalty: Decimal
    constraints: list[Constraint]
    execution_authorized: Literal[False] = False


def portfolio(document):
    constraints = []
    def add(name, used, limit, unit="currency"):
        used, limit = D(used), D(limit)
        if used > limit:
            raise ValueError("portfolio constraint exceeded")
        constraints.append(Constraint(name=name,used=used,limit=limit,headroom=limit-used,unit=unit))
    add("Budget",document.capital_used,document.budget)
    add("Modeled CVaR",document.risk.modeled_cvar_loss,document.risk.stop_loss_target)
    add("Active positions",len(document.positions),document.max_active_positions,"count")
    for name, used in sorted(document.exposures.items()):
        add(name,used,document.exposure_limits[name.split(":",1)[0]])
    penalty = document.risk.risk_aversion * document.risk.modeled_cvar_loss
    if abs(document.expected_incremental_profit-penalty-document.objective) > Decimal(".000001"):
        raise ValueError("portfolio objective mismatch")
    return PortfolioExplanation(plan_id=document.lineage.plan_id,objective=document.objective,
                                expected_profit=document.expected_incremental_profit,
                                risk_penalty=penalty,constraints=constraints)
