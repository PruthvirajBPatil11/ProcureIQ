"""Point-in-time observed input and prediction contracts for screening."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Self

from pydantic import Field, model_validator

from procure_iq.core.domain import DomainModel


class ForecastPoint(DomainModel):
    row_id: str
    product_id: str
    service_date: date
    observed_at: datetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    product_type: Literal["hotel", "flight"]
    lead_days: int = Field(gt=0)
    demand_p10: Decimal = Field(ge=0)
    demand_p50: Decimal = Field(ge=0)
    demand_p90: Decimal = Field(ge=0)
    price_p10: Decimal = Field(gt=0)
    price_p50: Decimal = Field(gt=0)
    price_p90: Decimal = Field(gt=0)
    cancellation_share: Decimal = Field(ge=0, le=1)

    @property
    def demand(self) -> tuple[Decimal, Decimal, Decimal]:
        return self.demand_p10, self.demand_p50, self.demand_p90

    @property
    def prices(self) -> tuple[Decimal, Decimal, Decimal]:
        return self.price_p10, self.price_p50, self.price_p90

    @model_validator(mode="after")
    def check_prediction(self) -> Self:
        if self.observed_at.utcoffset() != timedelta(0):
            raise ValueError("forecast cutoff must be UTC")
        if (self.service_date - self.observed_at.date()).days != self.lead_days:
            raise ValueError("forecast lead mismatch")
        if self.row_id != f"{self.product_id}:{self.service_date}:{self.lead_days}":
            raise ValueError("forecast row ID mismatch")
        if tuple(sorted(self.demand)) != self.demand or tuple(sorted(self.prices)) != self.prices:
            raise ValueError("crossing quantiles")
        return self


class ObservedOpportunity(DomainModel):
    row_id: str
    product_id: str
    service_date: date
    observed_at: datetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    product_type: Literal["hotel", "flight"]
    lead_days: int = Field(gt=0)
    city: str
    supplier: str
    route: str | None = None
    rate_plan: str | None = None
    departure_hour: int | None = Field(default=None, ge=0, le=23)
    capacity: int = Field(gt=0)
    confirmed: int = Field(ge=0)
    remaining_capacity: int = Field(ge=0)
    market_quote: Decimal = Field(gt=0)
    supplier_quote: Decimal = Field(gt=0)
    known_event_count: int = Field(ge=0)
    current_searches: int = Field(ge=0)
    current_bookings: int = Field(ge=0)
    pace_vs_prior_year_ratio: Decimal | None = Field(default=None, ge=0)
    comparison_available: bool
    contract_min_lot: int = Field(gt=0)
    salvage_share: Decimal = Field(ge=0, le=1)

    @model_validator(mode="after")
    def check_observed(self) -> Self:
        if self.observed_at.utcoffset() != timedelta(0):
            raise ValueError("observation cutoff must be UTC")
        if (self.service_date-self.observed_at.date()).days != self.lead_days:
            raise ValueError("observation lead mismatch")
        if self.row_id != f"{self.product_id}:{self.service_date}:{self.lead_days}":
            raise ValueError("observation row ID mismatch")
        if self.confirmed+self.remaining_capacity != self.capacity:
            raise ValueError("remaining capacity mismatch")
        if self.product_type == "hotel" and not self.rate_plan:
            raise ValueError("missing hotel rate plan")
        if self.product_type == "flight" and (not self.route or self.departure_hour is None):
            raise ValueError("missing flight route or departure")
        if not self.comparison_available and self.pace_vs_prior_year_ratio is not None:
            raise ValueError("pace ratio without prior-year comparison")
        return self


def validate_pair(observed: ObservedOpportunity, forecast: ForecastPoint) -> None:
    for field in ("row_id","product_id","service_date","observed_at",
                  "currency","product_type","lead_days"):
        if getattr(observed,field) != getattr(forecast,field):
            raise ValueError(f"forecast/observation mismatch: {field}")
    if forecast.demand_p90 > observed.remaining_capacity:
        raise ValueError("forecast demand exceeds observed remaining capacity")
