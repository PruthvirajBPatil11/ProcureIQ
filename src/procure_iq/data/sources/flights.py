"""Read locally supplied EaseMyTrip fare quotes; quotes are not bookings."""

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

from pydantic import Field

from procure_iq.data.adapters.to_canonical import required, source_rows
from procure_iq.data.contracts import DataModel


class FlightBenchmarkQuote(DataModel):
    airline: str
    source_city: str
    destination_city: str
    travel_class: str
    departure_category: str
    days_left: int = Field(ge=0)
    price_inr: Decimal = Field(gt=0)


def read_flight_quotes(path: str | Path) -> Iterator[FlightBenchmarkQuote]:
    for line, row in source_rows(path):
        try:
            yield FlightBenchmarkQuote(
                airline=required(row, "airline"), source_city=required(row, "source_city"),
                destination_city=required(row, "destination_city"),
                travel_class=required(row, "class"),
                departure_category=required(row, "departure_time"),
                days_left=int(required(row, "days_left")),
                price_inr=Decimal(required(row, "price")),
            )
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"flight CSV row {line}: {exc}") from exc
