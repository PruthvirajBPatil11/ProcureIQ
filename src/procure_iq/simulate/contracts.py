"""Strict decision and settlement boundaries for the historical simulator."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import NamedTuple

CENT = Decimal("0.01")
ZERO = Decimal(0)


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def decimal(value: float | int | str | Decimal) -> Decimal:
    return Decimal(str(value))


class OpportunityKey(NamedTuple):
    product_id: str
    service_date: date


@dataclass(frozen=True, slots=True)
class DecisionCandidate:
    """Only observable or completed historical information available at decision."""

    key: OpportunityKey
    decision_at: datetime
    product_type: str
    city: str
    currency: str
    capacity: int
    confirmed: int
    current_bookings: int
    current_searches: int
    event_ids: str
    market_quote: Decimal
    supplier_quote: Decimal
    unit_cost: Decimal
    financed_unit_cost: Decimal
    salvage_share: Decimal
    min_lot: int
    max_units: int
    history_service_date: date
    history_available_at: datetime
    history_net_increment: int


@dataclass(frozen=True, slots=True)
class SettlementOutcome:
    """Post-decision outcomes; never passed to an ordinary policy."""

    key: OpportunityKey
    final_confirmed: int
    net_increment: int
    addressable_units: int
    sale_price: Decimal


@dataclass(frozen=True, slots=True)
class Recommendation:
    key: OpportunityKey
    desired_units: int
    rank_score: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class Position:
    candidate: DecisionCandidate
    units: int
    reason: str

    @property
    def acquisition_cost(self) -> Decimal:
        return self.candidate.unit_cost * self.units

    @property
    def committed_capital(self) -> Decimal:
        return self.candidate.financed_unit_cost * self.units


@dataclass(frozen=True, slots=True)
class Settlement:
    position: Position
    sold_units: int
    unsold_units: int
    sale_revenue: Decimal
    salvage_revenue: Decimal
    financing_cost: Decimal
    foregone_commission: Decimal
    profit: Decimal
    incremental_profit: Decimal


@dataclass(frozen=True, slots=True)
class DailyResult:
    day: date
    baseline_commission: Decimal
    realized_incremental_profit: Decimal
    cumulative_incremental_profit: Decimal
    deployed_capital: Decimal
    active_positions: int
    equity_drawdown: Decimal
