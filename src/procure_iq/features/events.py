"""Point-in-time event joins; uncertainty not present in source is never fabricated."""

from collections.abc import Sequence

from procure_iq.data.contracts import MarketEvent, MarketObservation


def event_features(
    current: MarketObservation, city_events: Sequence[MarketEvent], cap: float,
) -> dict:
    visible = tuple(e for e in city_events if e.city == current.city
                    and e.starts <= current.stay_date <= e.ends
                    and e.known_at <= current.observed_at)
    expected = set(filter(None, current.known_event_ids.split("|")))
    if {e.event_id for e in visible} != expected:
        raise ValueError("event visibility mismatch; possible announcement leakage")
    demand = price = 1.0
    weather = 0
    modeled_severity = 0.0
    for event in visible:
        demand *= event.demand_multiplier
        price *= event.price_multiplier
        if event.kind == "weather_disruption":
            weather += 1
            modeled_severity = max(modeled_severity, 1 - event.demand_multiplier)
    return {
        "known_event_count": len(visible),
        "scheduled_surge_count": len(visible) - weather,
        "weather_disruption_count": weather,
        "announced_demand_multiplier": round(min(cap, demand), 10),
        "announced_price_multiplier": round(min(cap, price), 10),
        "modeled_weather_severity": round(max(0.0, modeled_severity), 10),
        "event_confidence_available": False,
    }
