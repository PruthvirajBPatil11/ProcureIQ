"""Exact accounting for choices and shared portfolio constraints."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from procure_iq.core.config import AppConfig
from procure_iq.opportunity.contracts import ObservedOpportunity
from procure_iq.opportunity.scoring import Score, scenario_profit
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.opportunity.significance import ScreeningMetrics, significance_reasons
from procure_iq.optimize.scenarios import Regime, cvar_loss, mean
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.simulate.contracts import decimal
from procure_iq.simulate.settings import BacktestSettings

ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class Candidate:
    observation: ObservedOpportunity
    score: Score


@dataclass(frozen=True, slots=True)
class Choice:
    candidate: Candidate
    units: int
    capital: Decimal
    profits: tuple[Decimal, ...]
    sold: tuple[int, ...]
    expected_profit: Decimal


def make_choice(candidate: Candidate, units: int, regimes: tuple[Regime, ...],
                economics: BacktestSettings) -> Choice:
    s = candidate.score
    if not s.min_lot <= units <= s.max_units or s.reasons:
        raise ValueError("quantity outside qualified capacity/minimum lot")
    demand = (s.addressable_p10, s.addressable_p50, s.addressable_p90)
    prices = (s.sale_p10, s.sale_p50, s.sale_p90)
    results = [scenario_profit(units, demand[r.demand_index], prices[r.price_index],
                               s.financed_unit_cost, s.salvage_per_unit,
                               decimal(economics.commission_rate), Decimal(r.count))
               for r in regimes]
    profits = tuple(r.incremental_profit for r in results)
    return Choice(candidate, units, s.financed_unit_cost * units, profits,
                  tuple(r.sold_units for r in results), mean(profits, regimes))


def choices_for(candidate: Candidate, regimes: tuple[Regime, ...],
                economics: BacktestSettings, config: AppConfig,
                screening: OpportunitySettings, cancellation_share: Decimal) -> list[Choice]:
    """Enumerate every nondominated possible integer size up to high demand.

    Beyond the highest demand, extra units cannot sell and salvage <= financed cost.
    A smaller size is weakly better in every state, with lower capital.
    """
    s = candidate.score
    if s.reasons:
        return []
    cap = min(s.max_units, max(s.min_lot, s.addressable_p90))
    result = []
    for q in range(s.min_lot, cap + 1):
        choice = make_choice(candidate, q, regimes, economics)
        roi = choice.expected_profit / choice.capital
        downside = mean(tuple(max(ZERO, -p) for p in choice.profits), regimes)
        loss_weight = mean(tuple(Decimal(p < 0) for p in choice.profits), regimes)
        metrics = ScreeningMetrics(
            choice.expected_profit, roi, Decimal(min(q, s.addressable_p50)) / q,
            loss_weight, roi - decimal(config.risk.risk_aversion) * downside / choice.capital,
        )
        if not significance_reasons(metrics, cancellation_share, screening):
            result.append(choice)
    return result


def group_keys(candidate: Candidate) -> tuple[tuple[str, str], ...]:
    o = candidate.observation
    keys = (("city", o.city), ("supplier", o.supplier))
    return keys + (("route", o.route),) if o.route else keys


def group_limits(config: AppConfig, settings: OptimizerSettings) -> dict[str, Decimal]:
    budget = config.budget.amount
    return {"city": budget * decimal(config.optimize.max_city_share),
            "supplier": budget * settings.max_supplier_share,
            "route": budget * settings.max_route_share}


@dataclass(frozen=True, slots=True)
class Portfolio:
    capital: Decimal
    expected_profit: Decimal
    cvar: Decimal
    worst_profit: Decimal
    objective: Decimal
    profits: tuple[Decimal, ...]
    exposures: dict[tuple[str, str], Decimal]


def audit(choices: list[Choice], config: AppConfig, settings: OptimizerSettings,
          regimes: tuple[Regime, ...]) -> Portfolio:
    """Recompute portfolio metrics in Decimal; never accept solver tolerance violations."""
    ids = {(c.candidate.observation.product_id, c.candidate.observation.service_date)
           for c in choices}
    if len(ids) != len(choices) or len(choices) > config.optimize.max_active_positions:
        raise ValueError("duplicate or excessive active positions")
    if len({c.candidate.observation.observed_at for c in choices}) > 1:
        raise ValueError("mixed decision snapshots")
    exposures: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for c in choices:
        s, o = c.candidate.score, c.candidate.observation
        if (s.reasons or not s.min_lot <= c.units <= min(s.max_units, o.remaining_capacity)
                or o.currency != config.budget.currency
                or c.capital != c.units * s.financed_unit_cost):
            raise ValueError("invalid portfolio position")
        for key in group_keys(c.candidate):
            exposures[key] += c.capital
    capital = sum((c.capital for c in choices), ZERO)
    limits = group_limits(config, settings)
    if capital > config.budget.amount or any(v > limits[k[0]] for k, v in exposures.items()):
        raise ValueError("portfolio capital or concentration limit exceeded")
    profits = tuple(sum((c.profits[i] for c in choices), ZERO) for i in range(len(regimes)))
    expected = mean(profits, regimes)
    risk = cvar_loss(profits, regimes, decimal(config.optimize.alpha))
    if risk > config.stop_loss_amount:
        raise ValueError("portfolio modeled CVaR exceeds stop-loss target")
    return Portfolio(capital, expected, risk, min(profits),
                     expected - decimal(config.risk.risk_aversion) * risk,
                     profits, dict(exposures))
