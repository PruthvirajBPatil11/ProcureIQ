"""Transparent illustrative price model; no claim of supplier pricing accuracy."""

from decimal import Decimal, ROUND_HALF_UP
from math import exp

from procure_iq.core.domain import ProductType
from procure_iq.data.contracts import InventoryItem
from procure_iq.data.simulator.settings import SimulatorSettings


def money(amount: float | Decimal) -> Decimal:
    return max(Decimal("0.01"), Decimal(str(amount)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    ))


def price_at(
    item: InventoryItem, lead: int, confirmed: int, event_factor: float,
    settings: SimulatorSettings,
) -> tuple[Decimal, Decimal]:
    gain = (
        settings.hotel_lead_gain if item.product_type == ProductType.HOTEL
        else settings.flight_lead_gain
    )
    scarcity_factor = 1 + settings.scarcity_price_gain * confirmed / item.capacity
    lead_factor = 1 + gain * exp(-lead / settings.lead_decay_days)
    price = money(float(item.base_price) * scarcity_factor * lead_factor * event_factor)
    return price, money(price * Decimal(str(settings.supplier_cost_share)))
