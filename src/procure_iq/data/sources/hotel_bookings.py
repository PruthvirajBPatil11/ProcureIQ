"""Read a locally supplied, licensed Hotel Booking Demand CSV."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

from pydantic import Field

from procure_iq.data.adapters.to_canonical import required, source_rows
from procure_iq.data.contracts import DataModel


class HotelBenchmarkBooking(DataModel):
    lead_days: int = Field(ge=0)
    arrival_date: date
    cancelled: bool
    adr_eur: Decimal
    channel: str


MONTHS = {
    name: i for i, name in enumerate((
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ), 1)
}


def read_hotel_bookings(path: str | Path) -> Iterator[HotelBenchmarkBooking]:
    """Accept combined/original CSV header styles; avoid exposing raw customer data."""
    for line, row in source_rows(path):
        try:
            month = required(row, "arrival_date_month")
            cancelled = int(required(row, "is_canceled"))
            if cancelled not in (0, 1):
                raise ValueError("is_canceled must be 0 or 1")
            yield HotelBenchmarkBooking(
                lead_days=int(required(row, "lead_time")),
                arrival_date=date(
                    int(required(row, "arrival_date_year")),
                    MONTHS[month.title()],
                    int(required(row, "arrival_date_day_of_month")),
                ),
                cancelled=bool(cancelled), adr_eur=Decimal(required(row, "adr")),
                channel=required(row, "distribution_channel"),
            )
        except (ValueError, ArithmeticError, KeyError) as exc:
            raise ValueError(f"hotel CSV row {line}: {exc}") from exc
