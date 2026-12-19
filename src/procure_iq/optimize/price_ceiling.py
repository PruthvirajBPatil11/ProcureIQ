"""Standalone acquisition-price ceiling at fixed quantity, not a portfolio approval."""
from decimal import Decimal

from procure_iq.core.config import AppConfig
from procure_iq.opportunity.scoring import scenario_profit
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.optimize.constraints import Choice
from procure_iq.optimize.scenarios import Regime, mean
from procure_iq.simulate.contracts import cents, decimal
from procure_iq.simulate.settings import BacktestSettings


def price_ceiling(choice: Choice, config: AppConfig, screening: OpportunitySettings,
                  economics: BacktestSettings, regimes: tuple[Regime, ...]) -> Decimal | None:
    """Largest cent cost meeting expected contribution and ROI hurdles.

    Recalculate financing and salvage at each candidate acquisition price. This is not
    a negotiated quote: re-optimize portfolio constraints before accepting a higher cost.
    """
    o = choice.candidate.observation
    s = choice.candidate.score
    q = choice.units
    demand = (s.addressable_p10, s.addressable_p50, s.addressable_p90)
    sale = (s.sale_p10, s.sale_p50, s.sale_p90)
    if not any(choice.sold):
        return None

    def passes(value: int) -> bool:
        cost = Decimal(value) / 100
        financed = cost + cents(cost * decimal(config.optimize.annual_cost_of_capital)
                                * o.lead_days / 365)
        salvage = cents(cost * o.salvage_share)
        values = tuple(scenario_profit(q, demand[r.demand_index], sale[r.price_index],
                                      financed, salvage, decimal(economics.commission_rate),
                                      Decimal(r.count)).incremental_profit for r in regimes)
        expected = mean(values, regimes)
        return expected >= max(screening.min_expected_incremental_profit,
                               screening.min_expected_incremental_roi * financed * q)

    if not passes(1):
        return None
    lo, hi = 1, max(2, int(s.unit_cost * 100) + 1)
    while passes(hi):
        lo, hi = hi, hi * 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if passes(mid):
            lo = mid
        else:
            hi = mid
    return Decimal(lo) / 100
