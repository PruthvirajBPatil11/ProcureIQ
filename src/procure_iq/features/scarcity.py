"""Capacity and quote features using observed, not latent demand."""

from procure_iq.data.contracts import InventoryItem, MarketObservation
from procure_iq.features.pace import relative_change, safe_ratio


def scarcity_features(
    item: InventoryItem, current: MarketObservation, previous: MarketObservation | None,
    cumulative_bookings: int,
) -> dict:
    if current.capacity != item.capacity or current.currency != item.currency:
        raise ValueError("catalog/observation capacity or currency mismatch")
    return {
        "capacity": current.capacity,
        "confirmed": current.confirmed,
        "occupancy": safe_ratio(current.confirmed, current.capacity),
        "remaining_capacity": current.capacity - current.confirmed,
        "gross_bookings_capacity_ratio": safe_ratio(cumulative_bookings, current.capacity),
        "sold_out": current.sold_out_flag,
        "market_quote": float(current.market_price),
        "supplier_quote": float(current.supplier_price),
        "quoted_spread": float(current.market_price - current.supplier_price),
        "quote_relative_base": round(float(current.market_price / item.base_price), 10),
        "quote_relative_change": relative_change(
            float(current.market_price), float(previous.market_price) if previous else None,
        ),
    }
