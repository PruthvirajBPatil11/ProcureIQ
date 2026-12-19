"""Booking and search pace computed exclusively from observed prefix."""

from collections.abc import Sequence

from procure_iq.data.contracts import MarketObservation


def relative_change(current: float, previous: float | None) -> float | None:
    if previous is None or previous == 0:
        return None
    return round((current - previous) / previous, 10)


def safe_ratio(numerator: int | float, denominator: int | float) -> float | None:
    return round(numerator / denominator, 10) if denominator else None


def pace_features(prefix: Sequence[MarketObservation]) -> dict:
    if not prefix:
        raise ValueError("empty checkpoint prefix")
    current = prefix[-1]
    previous = prefix[-2] if len(prefix) > 1 else None
    gross = sum(r.bookings for r in prefix)
    canceled = sum(r.cancellations for r in prefix)
    searches = sum(r.searches for r in prefix)
    gap = previous.lead_days - current.lead_days if previous else None
    if gross - canceled != current.confirmed or (gap is not None and gap <= 0):
        raise ValueError("invalid pace prefix")
    return {
        "current_bookings": current.bookings,
        "current_cancellations": current.cancellations,
        "cumulative_bookings": gross,
        "cumulative_cancellations": canceled,
        "cancellation_share_so_far": safe_ratio(canceled, gross) or 0.0,
        "net_booking_change": current.bookings - current.cancellations,
        "booking_rate_per_day": safe_ratio(current.bookings, gap) if gap else None,
        "current_searches": current.searches, "cumulative_searches": searches,
        "look_to_book_ratio": safe_ratio(current.searches, current.bookings),
        "booking_conversion_rate": safe_ratio(current.bookings, current.searches),
        "search_relative_change": relative_change(
            current.searches, previous.searches if previous else None,
        ),
    }
