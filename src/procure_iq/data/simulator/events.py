"""Synthetic event catalogue with explicit announcement timestamps."""

from datetime import date, datetime, time, timedelta, timezone

from procure_iq.data.contracts import MarketEvent
from procure_iq.data.simulator.settings import SimulatorSettings


def event_catalogue(
    start: date, end: date, settings: SimulatorSettings,
) -> tuple[MarketEvent, ...]:
    result = []
    day, i = start, 0
    while day < end:
        weather = (i + 1) % settings.weather_every_n_events == 0
        announcement = settings.surprise_announcement_days if weather else (
            settings.scheduled_announcement_days
        )
        result.append(MarketEvent(
            event_id=f"event-{i:04d}", city=settings.cities[i % len(settings.cities)],
            kind="weather_disruption" if weather else "scheduled_surge",
            starts=day, ends=day + timedelta(days=settings.event_duration_days - 1),
            known_at=datetime.combine(day - timedelta(days=announcement), time(), timezone.utc),
            demand_multiplier=settings.weather_demand_multiplier if weather else (
                settings.event_demand_multiplier
            ),
            price_multiplier=settings.weather_price_multiplier if weather else (
                settings.event_price_multiplier
            ),
        ))
        i += 1
        day += timedelta(days=settings.event_every_days)
    return tuple(result)


def visible_event_effects(
    events: tuple[MarketEvent, ...], city: str, stay: date, observed_at: datetime,
    cap: float,
) -> tuple[float, float, str]:
    demand, price, ids = 1.0, 1.0, []
    for event in events:
        if event.city == city and event.starts <= stay <= event.ends and (
            event.known_at <= observed_at
        ):
            demand *= event.demand_multiplier
            price *= event.price_multiplier
            ids.append(event.event_id)
    return min(cap, demand), min(cap, price), "|".join(ids)
