"""Deterministic synthetic world with observable checkpoint and restricted oracle outputs."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, datetime, timedelta, time, timezone
from typing import NamedTuple
from decimal import Decimal

from numpy.random import default_rng, Generator

from procure_iq.core.config import AppConfig
from procure_iq.core.domain import ProductType
from procure_iq.data.contracts import BookingRecord, InventoryItem, MarketObservation, OracleOutcome, MarketEvent
from procure_iq.data.simulator.cancellations import cancel_units
from procure_iq.data.simulator.demand import demand_mean
from procure_iq.data.simulator.events import event_catalogue, visible_event_effects
from procure_iq.data.simulator.pricing import money, price_at
from procure_iq.data.simulator.settings import SimulatorSettings
from procure_iq.data.sources.priors import Calibration, hotel_weights


class Checkpoint(NamedTuple):
    observable: MarketObservation
    bookings: tuple[BookingRecord, ...]
    oracle: OracleOutcome


def history_start(as_of: date, months: int) -> date:
    target = as_of.year * 12 + as_of.month - 1 - months
    year, month = divmod(target, 12)
    month += 1
    return date(year, month, min(as_of.day, monthrange(year, month)[1]))


def catalog(config: AppConfig, settings: SimulatorSettings) -> tuple[InventoryItem, ...]:
    items = []
    for c, city in enumerate(settings.cities):
        for h, tier in enumerate(settings.tier_price_factors):
            for r, rate in enumerate(settings.hotel_rate_plans):
                items.append(InventoryItem(
                    product_id=f"h-{c:02d}-{h:02d}-{r:02d}", product_type="hotel",
                    city=city, supplier=f"synthetic-hotel-{c:02d}-{h:02d}",
                    capacity=settings.hotel_capacity,
                    base_price=money(settings.hotel_base_price * tier *
                                     settings.rate_plan_price_factors[r]),
                    currency=config.budget.currency, rate_plan=rate,
                ))
    for r, (origin, destination) in enumerate(settings.routes):
        for hour in settings.departure_hours:
            items.append(InventoryItem(
                product_id=f"f-{r:02d}-{hour:02d}", product_type="flight",
                city=destination, supplier=f"synthetic-airline-{r:02d}",
                capacity=settings.flight_capacity, base_price=money(settings.flight_base_price),
                currency=config.budget.currency, route=f"{origin}-{destination}",
                departure_hour=hour,
            ))
    return tuple(items)


def checkpoint_records(
    item: InventoryItem, stay: date, observed_at: datetime, lead: int,
    agent_cancel: int, direct_cancel: int, agent_buy: int, direct_buy: int,
    quote: Decimal, sold_out: bool,
) -> tuple[BookingRecord, ...]:
    result = []
    for channel, cancelled, units in (
        ("agent", True, agent_cancel), ("direct", True, direct_cancel),
        ("agent", False, agent_buy), ("direct", False, direct_buy),
    ):
        if units:
            result.append(BookingRecord(
                record_id=f"{item.product_id}:{stay}:{lead}:{channel}:{int(cancelled)}",
                product_id=item.product_id, product_type=item.product_type,
                city=item.city, supplier=item.supplier, stay_date=stay,
                booking_ts=observed_at, lead_days=lead, units=units, price=quote,
                cancelled=cancelled, sold_out_flag=sold_out, channel=channel,
                agent_id="synthetic-agency" if channel == "agent" else None,
                currency=item.currency,
            ))
    return tuple(result)


def simulate_item(
    item: InventoryItem, stay: date, rng: Generator, settings: SimulatorSettings,
    events: tuple[MarketEvent, ...], calibration: Calibration | None = None,
) -> Iterator[Checkpoint]:
    agent = direct = 0
    weights = hotel_weights(settings, calibration) if (
        item.product_type == ProductType.HOTEL
    ) else settings.lead_weights
    for lead, weight in zip(settings.lead_days, weights):
        observed_at = datetime.combine(stay - timedelta(days=lead), time(), timezone.utc)
        demand_factor, event_price, event_ids = visible_event_effects(
            events, item.city, stay, observed_at, settings.max_event_multiplier
        )
        starting = agent + direct
        agent_cancel, direct_cancel = cancel_units(agent, direct, rng, settings)
        agent -= agent_cancel
        direct -= direct_cancel
        market_price, supplier_price = price_at(
            item, lead, agent + direct, event_price, settings,
        )
        requested = int(rng.poisson(demand_mean(
            item, stay, weight, market_price, demand_factor, settings
        )))
        accepted = min(requested, item.capacity - agent - direct)
        agent_buy = int(rng.binomial(accepted, settings.agent_share))
        direct_buy = accepted - agent_buy
        agent += agent_buy
        direct += direct_buy
        confirmed = agent + direct
        sold_out = confirmed == item.capacity
        searches = int(rng.poisson(requested * settings.search_multiplier))
        observation = MarketObservation(
            product_id=item.product_id, product_type=item.product_type,
            city=item.city, stay_date=stay, observed_at=observed_at, lead_days=lead,
            capacity=item.capacity, starting_confirmed=starting,
            cancellations=agent_cancel + direct_cancel, bookings=accepted, confirmed=confirmed,
            searches=searches, market_price=market_price, supplier_price=supplier_price,
            sold_out_flag=sold_out, known_event_ids=event_ids, currency=item.currency,
        )
        yield Checkpoint(
            observation,
            checkpoint_records(item, stay, observed_at, lead, agent_cancel, direct_cancel,
                               agent_buy, direct_buy, market_price, sold_out),
            OracleOutcome(product_id=item.product_id, stay_date=stay, observed_at=observed_at,
                          requested_units=requested, accepted_units=accepted,
                          rejected_units=requested - accepted),
        )


def checkpoints(
    config: AppConfig, settings: SimulatorSettings, *,
    limit_days: int | None = None, calibration: Calibration | None = None,
) -> Iterator[Checkpoint]:
    """Iterate service dates; chronological replay is a separate bounded-disk operation."""
    start = history_start(settings.as_of, config.data.history_months)
    if limit_days is not None:
        if limit_days < 1:
            raise ValueError("limit_days must be positive")
        start = max(start, settings.as_of - timedelta(days=limit_days))
    events = event_catalogue(start, settings.as_of, settings)
    by_city = {city: tuple(e for e in events if e.city == city) for city in settings.cities}
    items = catalog(config, settings)
    rng = default_rng(config.data.seed)
    for offset in range((settings.as_of - start).days):
        stay = start + timedelta(days=offset)
        for item in items:
            yield from simulate_item(item, stay, rng, settings, by_city[item.city], calibration)
