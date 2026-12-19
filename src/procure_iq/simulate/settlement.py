"""Explicit contribution accounting, not an actual supplier/customer cash ledger."""

from decimal import Decimal

from procure_iq.simulate.contracts import Position, Settlement, SettlementOutcome, cents, decimal
from procure_iq.simulate.settings import BacktestSettings


def commission(outcome: SettlementOutcome, settings: BacktestSettings) -> Decimal:
    return cents(outcome.sale_price * decimal(settings.commission_rate)) * outcome.addressable_units


def settle(position: Position, outcome: SettlementOutcome, settings: BacktestSettings) -> Settlement:
    if position.candidate.key != outcome.key:
        raise ValueError("settlement position mismatch")
    if not position.candidate.min_lot <= position.units <= position.candidate.max_units:
        raise ValueError("position violates lot/capacity limits")
    sold = min(position.units, outcome.addressable_units)
    unsold = position.units - sold
    revenue = outcome.sale_price * sold
    salvage = cents(position.candidate.unit_cost * position.candidate.salvage_share) * unsold
    finance = position.committed_capital - position.acquisition_cost
    foregone = cents(outcome.sale_price * decimal(settings.commission_rate)) * sold
    profit = revenue + salvage - position.acquisition_cost - finance
    return Settlement(
        position=position, sold_units=sold, unsold_units=unsold, sale_revenue=revenue,
        salvage_revenue=salvage, financing_cost=finance, foregone_commission=foregone,
        profit=profit, incremental_profit=profit - foregone,
    )
