"""Reference policies receive decision-time information only."""

from collections.abc import Sequence, Mapping
from decimal import Decimal, ROUND_FLOOR
from typing import Protocol
from random import Random

from procure_iq.simulate.contracts import (
    DecisionCandidate, OpportunityKey, Position, Recommendation, SettlementOutcome,
    decimal, cents,
)
from procure_iq.simulate.settings import BacktestSettings


class Policy(Protocol):
    name: str

    def recommend(self, candidates: Sequence[DecisionCandidate]) -> list[Recommendation]:
        ...


def eligible(c: DecisionCandidate) -> bool:
    return c.max_units >= c.min_lot


def unit_margin(c: DecisionCandidate, settings: BacktestSettings) -> Decimal:
    price = cents(c.market_quote * decimal(settings.sale_quote_multiplier))
    return price - cents(price * decimal(settings.commission_rate)) - c.financed_unit_cost


class NoPrebuy:
    name = "no_prebuy"

    def recommend(self, candidates: Sequence[DecisionCandidate]) -> list[Recommendation]:
        return []


class LastYearSame:
    name = "last_year_same"

    def __init__(self, settings: BacktestSettings):
        self.settings = settings

    def recommend(self, candidates: Sequence[DecisionCandidate]) -> list[Recommendation]:
        orders = []
        for c in candidates:
            forecast = int((Decimal(c.history_net_increment) *
                            decimal(self.settings.growth_multiplier) *
                            decimal(self.settings.addressable_share)).to_integral_value(
                                rounding=ROUND_FLOOR))
            qty = min(c.max_units, forecast)
            margin = unit_margin(c, self.settings)
            if eligible(c) and qty >= c.min_lot and margin > 0:
                orders.append(Recommendation(
                    c.key, qty, margin / c.financed_unit_cost,
                    f"prior-year net increment {c.history_net_increment}; forecast {forecast}",
                ))
        return sorted(orders, key=lambda r: (-r.rank_score, r.key))


class BuyAllHot:
    name = "buy_all_hot"

    def __init__(self, settings: BacktestSettings):
        self.settings = settings

    def recommend(self, candidates: Sequence[DecisionCandidate]) -> list[Recommendation]:
        orders = []
        for c in candidates:
            occupancy = Decimal(c.confirmed) / Decimal(c.capacity)
            event = self.settings.hot_event_signal and bool(c.event_ids)
            if eligible(c) and (occupancy >= decimal(self.settings.hot_occupancy_threshold)
                                or event):
                orders.append(Recommendation(
                    c.key, c.max_units, occupancy + int(event),
                    f"hot occupancy {occupancy:.3f}; known event={event}",
                ))
        return sorted(orders, key=lambda r: (-r.rank_score, r.key))


class RandomPolicy:
    name = "random"

    def __init__(self, settings: BacktestSettings):
        self.rng = Random(settings.random_seed)

    def recommend(self, candidates: Sequence[DecisionCandidate]) -> list[Recommendation]:
        choices = sorted((c for c in candidates if eligible(c)), key=lambda c: c.key)
        self.rng.shuffle(choices)
        return [
            Recommendation(
                c.key, self.rng.randint(c.min_lot, c.max_units), Decimal(0), "seeded random lot",
            ) for c in choices
        ]


def baseline_policies(settings: BacktestSettings) -> dict[str, Policy]:
    return {
        "no_prebuy": NoPrebuy(), "last_year_same": LastYearSame(settings),
        "buy_all_hot": BuyAllHot(settings), "random": RandomPolicy(settings),
    }


def oracle_recommendations(
    candidates: Sequence[DecisionCandidate], outcomes: Mapping[OpportunityKey, SettlementOutcome],
    settings: BacktestSettings,
) -> list[Recommendation]:
    """Hindsight reference only. Greedy with future outcomes; NOT an optimal upper bound."""
    from procure_iq.simulate.settlement import settle

    orders = []
    for c in candidates:
        if not eligible(c):
            continue
        outcome = outcomes[c.key]
        qty = min(c.max_units, max(c.min_lot, outcome.addressable_units))
        if qty < c.min_lot:
            continue
        position = Position(c, qty, "hindsight")
        result = settle(position, outcome, settings)
        if result.incremental_profit > 0:
            orders.append(Recommendation(
                c.key, qty, result.incremental_profit / position.committed_capital,
                "CLAIRVOYANT evaluation reference; not a deployable policy",
            ))
    return sorted(orders, key=lambda r: (-r.rank_score, r.key))
