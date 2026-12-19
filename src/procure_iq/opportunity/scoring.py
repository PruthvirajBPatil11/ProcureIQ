"""Minimum-lot illustrative economics and risk-aware opportunity score.

Use net demand directly: never haircut it again by predicted cancellations.
The independently weighted three-by-three grid is not a fitted joint distribution.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from itertools import product

from procure_iq.core.config import AppConfig
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity, validate_pair
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.opportunity.significance import ScreeningMetrics, significance_reasons
from procure_iq.simulate.contracts import cents, decimal
from procure_iq.simulate.settings import BacktestSettings

ZERO = Decimal(0)
ONE = Decimal(1)
RATIO_PRECISION = Decimal("0.0000000001")


def floor_units(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def ratio(value: Decimal) -> Decimal:
    return value.quantize(RATIO_PRECISION)


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    sold_units: int
    cash_profit: Decimal
    incremental_profit: Decimal
    weight: Decimal


def scenario_profit(lot: int, demand: int, sale: Decimal, financed: Decimal,
                    salvage: Decimal, commission_rate: Decimal, weight: Decimal
                    ) -> ScenarioResult:
    sold = min(lot,demand)
    cash = sale*sold + salvage*(lot-sold) - financed*lot
    incremental = cash - cents(sale*commission_rate)*sold
    return ScenarioResult(sold,cash,incremental,weight)


@dataclass(frozen=True, slots=True)
class Score:
    min_lot: int
    max_units: int
    evaluated_units: int
    unit_cost: Decimal
    financed_unit_cost: Decimal
    salvage_per_unit: Decimal
    addressable_p10: int
    addressable_p50: int
    addressable_p90: int
    sale_p10: Decimal
    sale_p50: Decimal
    sale_p90: Decimal
    committed_capital: Decimal
    expected_cash_profit: Decimal | None
    expected_incremental_profit: Decimal | None
    expected_incremental_roi: Decimal | None
    expected_downside_loss: Decimal | None
    loss_weight: Decimal | None
    worst_grid_incremental_profit: Decimal | None
    expected_sell_through: Decimal | None
    median_sell_through: Decimal | None
    break_even_sell_through_p50: Decimal | None
    risk_adjusted_roi: Decimal | None
    reasons: tuple[str, ...]


def score_opportunity(obs: ObservedOpportunity, fc: ForecastPoint, config: AppConfig,
                      economics: BacktestSettings, settings: OpportunitySettings) -> Score:
    validate_pair(obs,fc)
    if obs.currency != config.budget.currency:
        raise ValueError("opportunity currency differs from budget")
    min_lot = max(obs.contract_min_lot,config.risk.min_lot_hotel if obs.product_type=="hotel"
                  else config.risk.min_lot_flight)
    unit_cost = cents(obs.supplier_quote*(ONE-decimal(economics.prebuy_discount)))
    if unit_cost <= 0:
        raise ValueError("rounded acquisition cost is zero")
    finance = cents(unit_cost*decimal(config.optimize.annual_cost_of_capital)*
                    Decimal(obs.lead_days)/Decimal(365))
    financed = unit_cost+finance
    salvage = cents(unit_cost*obs.salvage_share)
    addressable = tuple(floor_units(q*decimal(economics.addressable_share)) for q in fc.demand)
    prices = tuple(cents(q*decimal(economics.sale_quote_multiplier)) for q in fc.prices)
    cap = min(obs.remaining_capacity, floor_units(config.budget.amount/financed),
              floor_units(config.budget.amount*decimal(config.optimize.max_city_share)/financed))
    base = dict(min_lot=min_lot,max_units=cap,unit_cost=unit_cost,financed_unit_cost=financed,
                salvage_per_unit=salvage,addressable_p10=addressable[0],
                addressable_p50=addressable[1],addressable_p90=addressable[2],
                sale_p10=prices[0],sale_p50=prices[1],sale_p90=prices[2])
    if cap < min_lot or obs.lead_days > config.data.horizon_days:
        reasons = []
        if obs.remaining_capacity < min_lot:
            reasons.append("insufficient_capacity")
        if floor_units(config.budget.amount/financed) < min_lot:
            reasons.append("insufficient_budget")
        if floor_units(config.budget.amount*decimal(config.optimize.max_city_share)/financed)<min_lot:
            reasons.append("single_city_cap")
        if obs.lead_days > config.data.horizon_days:
            reasons.append("outside_planning_horizon")
        return Score(**base,evaluated_units=0,committed_capital=ZERO,expected_cash_profit=None,
                     expected_incremental_profit=None,expected_incremental_roi=None,
                     expected_downside_loss=None,loss_weight=None,worst_grid_incremental_profit=None,
                     expected_sell_through=None,median_sell_through=None,
                     break_even_sell_through_p50=None,risk_adjusted_roi=None,reasons=tuple(reasons))
    lot = min_lot
    capital = financed*lot
    commission = decimal(economics.commission_rate)
    grid = [
        scenario_profit(lot,addressable[i],prices[j],financed,salvage,commission,
                        settings.scenario_weights[i]*settings.scenario_weights[j])
        for i,j in product(range(3),repeat=2)
    ]
    expected = sum(g.incremental_profit*g.weight for g in grid)
    expected_cash = sum(g.cash_profit*g.weight for g in grid)
    downside = sum(max(ZERO,-g.incremental_profit)*g.weight for g in grid)
    loss_weight = sum((g.weight for g in grid if g.incremental_profit<0),ZERO)
    sell_through = sum(Decimal(g.sold_units)*g.weight for g in grid)/lot
    median_sell = Decimal(min(lot,addressable[1]))/lot
    roi = expected/capital
    score = roi-decimal(config.risk.risk_aversion)*downside/capital
    net_sale = prices[1]-cents(prices[1]*commission)
    break_even = (financed-salvage)/(net_sale-salvage) if net_sale>salvage else None
    metrics = ScreeningMetrics(expected,roi,median_sell,loss_weight,score)
    reasons = significance_reasons(metrics,fc.cancellation_share,settings)
    return Score(**base,evaluated_units=lot,committed_capital=capital,
                 expected_cash_profit=cents(expected_cash),expected_incremental_profit=cents(expected),
                 expected_incremental_roi=ratio(roi),expected_downside_loss=cents(downside),
                 loss_weight=ratio(loss_weight),
                 worst_grid_incremental_profit=min(g.incremental_profit for g in grid),
                 expected_sell_through=ratio(sell_through),median_sell_through=ratio(median_sell),
                 break_even_sell_through_p50=ratio(break_even) if break_even is not None else None,
                 risk_adjusted_roi=ratio(score),reasons=reasons)
