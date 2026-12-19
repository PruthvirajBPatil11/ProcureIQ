"""Seasonality, weekday, price and observed event effects on synthetic booking requests."""

from datetime import date
from math import cos, pi
from decimal import Decimal

from procure_iq.core.domain import ProductType
from procure_iq.data.contracts import InventoryItem
from procure_iq.data.simulator.settings import SimulatorSettings


def demand_mean(
    item: InventoryItem, service_date: date, weight: float, price: Decimal,
    event_factor: float, settings: SimulatorSettings,
) -> float:
    season = 1 + settings.season_amplitude * cos(2 * pi * service_date.timetuple().tm_yday / 365.25)
    weekend_factor = 1.0
    if service_date.weekday() >= 5:
        weekend_factor = (
            settings.weekend_hotel_multiplier if item.product_type == ProductType.HOTEL
            else settings.weekend_flight_multiplier
        )
    price_factor = (float(price / item.base_price)) ** (-settings.price_elasticity)
    return (
        item.capacity * settings.base_demand_ratio * weight * season
        * weekend_factor * event_factor * price_factor
    )
