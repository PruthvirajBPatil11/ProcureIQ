"""Completed service-day feature history with strict as-of bisect boundaries."""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from collections.abc import Sequence

from procure_iq.data.contracts import MarketObservation
from procure_iq.features.pace import safe_ratio


@dataclass(frozen=True, slots=True)
class CompletedDay:
    service_date: date
    available_at: datetime
    final_confirmed: int
    capacity: int
    final_quote: float
    gross_bookings: int
    cancellations: int
    confirmed_by_lead: dict[int, int]


class CompletedHistory:
    """Only append a completed group; query by final availability, never by stay-date alone."""

    def __init__(self):
        self.times: list[datetime] = []
        self.days: dict[date, CompletedDay] = {}
        # Cumulative prefix sums for O(log n) trailing windows.
        self.occupancy: list[float] = [0.0]
        self.quote: list[float] = [0.0]
        self.gross: list[int] = [0]
        self.cancel: list[int] = [0]

    def append_completed(self, snapshots: Sequence[MarketObservation]) -> None:
        if not snapshots or snapshots[-1].lead_days != 0:
            raise ValueError("history needs final checkpoint")
        final = snapshots[-1]
        if self.times and final.observed_at <= self.times[-1]:
            raise ValueError("completed history not sorted")
        summary = CompletedDay(
            final.stay_date, final.observed_at, final.confirmed, final.capacity,
            float(final.market_price), sum(r.bookings for r in snapshots),
            sum(r.cancellations for r in snapshots), {r.lead_days: r.confirmed for r in snapshots},
        )
        self.days[final.stay_date] = summary
        self.times.append(final.observed_at)
        self.occupancy.append(self.occupancy[-1] + final.confirmed / final.capacity)
        self.quote.append(self.quote[-1] + float(final.market_price))
        self.gross.append(self.gross[-1] + summary.gross_bookings)
        self.cancel.append(self.cancel[-1] + summary.cancellations)

    def trailing(self, cutoff: datetime, days: int, label: str) -> dict:
        lo = bisect_left(self.times, cutoff - timedelta(days=days))
        hi = bisect_left(self.times, cutoff)
        count = hi - lo
        return {
            f"trailing_{label}_count": count,
            f"trailing_{label}_final_occupancy": round(
                (self.occupancy[hi] - self.occupancy[lo]) / count, 10
            ) if count else None,
            f"trailing_{label}_mean_final_quote": round(
                (self.quote[hi] - self.quote[lo]) / count, 10
            ) if count else None,
            f"trailing_{label}_cancellation_share": safe_ratio(
                self.cancel[hi] - self.cancel[lo], self.gross[hi] - self.gross[lo]
            ) if count else None,
        }

    def comparable(self, current: MarketObservation, lag_days: int) -> dict:
        previous = self.days.get(current.stay_date - timedelta(days=lag_days))
        prior_confirmed = None
        if previous is not None and previous.available_at < current.observed_at:
            prior_confirmed = previous.confirmed_by_lead.get(current.lead_days)
        available = previous is not None and prior_confirmed is not None
        return {
            "comparison_available": available,
            "prior_year_same_lead_confirmed": prior_confirmed if available else None,
            "prior_year_final_confirmed": previous.final_confirmed if available else None,
            "prior_year_remaining_net": max(
                0, previous.final_confirmed - prior_confirmed
            ) if available else None,
            "pace_vs_prior_year_ratio": safe_ratio(current.confirmed, prior_confirmed)
            if available else None,
        }
