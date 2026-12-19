"""Feature and label schemas: numeric/categorical inputs separated from target columns."""

from datetime import date, datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from procure_iq.data.contracts import DataModel

Split = Literal["train", "validation", "test", "purged"]


class FeatureRow(DataModel):
    # Metadata only (never model input)
    row_id: str
    product_id: str
    service_date: date
    observed_at: datetime
    split: Split
    currency: str
    provenance: Literal["synthetic"] = "synthetic"

    # Model input columns (all known at observed_at)
    product_type: Literal["hotel", "flight"]
    city: str
    route: str | None
    rate_plan: str | None
    departure_hour: int | None
    service_month: int
    service_weekday: int
    service_is_weekend: bool
    service_doy_sin: float
    service_doy_cos: float
    lead_days: int = Field(gt=0)
    previous_checkpoint_available: bool
    days_since_previous: int | None
    capacity: int = Field(gt=0)
    confirmed: int = Field(ge=0)
    current_bookings: int = Field(ge=0)
    current_cancellations: int = Field(ge=0)
    cumulative_bookings: int = Field(ge=0)
    cumulative_cancellations: int = Field(ge=0)
    cancellation_share_so_far: float
    net_booking_change: int
    booking_rate_per_day: float | None
    current_searches: int = Field(ge=0)
    cumulative_searches: int = Field(ge=0)
    look_to_book_ratio: float | None
    booking_conversion_rate: float | None
    search_relative_change: float | None
    occupancy: float
    remaining_capacity: int = Field(ge=0)
    gross_bookings_capacity_ratio: float
    sold_out: bool
    market_quote: float = Field(gt=0)
    supplier_quote: float = Field(gt=0)
    quoted_spread: float
    quote_relative_base: float
    quote_relative_change: float | None
    known_event_count: int = Field(ge=0)
    scheduled_surge_count: int = Field(ge=0)
    weather_disruption_count: int = Field(ge=0)
    announced_demand_multiplier: float = Field(gt=0)
    announced_price_multiplier: float = Field(gt=0)
    modeled_weather_severity: float = Field(ge=0, le=1)
    event_confidence_available: bool
    comparison_available: bool
    prior_year_same_lead_confirmed: int | None
    prior_year_final_confirmed: int | None
    prior_year_remaining_net: int | None
    pace_vs_prior_year_ratio: float | None
    trailing_short_count: int = Field(ge=0)
    trailing_short_final_occupancy: float | None
    trailing_short_mean_final_quote: float | None
    trailing_short_cancellation_share: float | None
    trailing_long_count: int = Field(ge=0)
    trailing_long_final_occupancy: float | None
    trailing_long_mean_final_quote: float | None
    trailing_long_cancellation_share: float | None

    @model_validator(mode="after")
    def check_bounds(self) -> Self:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observation timestamp must have timezone")
        if (self.service_date - self.observed_at.date()).days != self.lead_days:
            raise ValueError("feature lead time mismatch")
        if self.confirmed + self.remaining_capacity != self.capacity:
            raise ValueError("feature capacity mismatch")
        if self.cumulative_bookings - self.cumulative_cancellations != self.confirmed:
            raise ValueError("feature booking pace reconciliation failed")
        if not 0 <= self.occupancy <= 1 or not 0 <= self.cancellation_share_so_far <= 1:
            raise ValueError("invalid occupancy or cancellation rate")
        if self.sold_out != (self.confirmed == self.capacity):
            raise ValueError("feature sold-out flag mismatch")
        return self


class LabelRow(DataModel):
    row_id: str
    product_id: str
    service_date: date
    observed_at: datetime
    label_available_at: datetime
    split: Split
    # Deliberately observable-only demand proxy; denied demand is not observed.
    remaining_net_confirmed: int = Field(ge=0)
    future_accepted_bookings: int = Field(ge=0)
    future_cancellations: int = Field(ge=0)
    future_cancellation_share: float = Field(ge=0, le=1)
    final_confirmed: int = Field(ge=0)
    final_market_quote: float = Field(gt=0)
    future_weighted_market_quote: float | None
    future_sold_out: bool
    final_sold_out: bool

    @model_validator(mode="after")
    def check_time(self) -> Self:
        if self.label_available_at <= self.observed_at:
            raise ValueError("labels must be strictly after cutoff")
        if self.label_available_at.date() != self.service_date:
            raise ValueError("label availability does not match service date")
        return self


METADATA_COLUMNS = (
    "row_id", "product_id", "service_date", "observed_at", "split", "currency", "provenance",
)
CATEGORICAL_COLUMNS = ("product_type", "city", "route", "rate_plan")
# Derived from schema, but metadata has an explicit denylist. Labels never imported into features.
MODEL_COLUMNS = tuple(field for field in FeatureRow.model_fields if field not in METADATA_COLUMNS)
NUMERIC_COLUMNS = tuple(field for field in MODEL_COLUMNS if field not in CATEGORICAL_COLUMNS)
TARGET_COLUMNS = (
    "remaining_net_confirmed", "future_accepted_bookings", "future_cancellations",
    "future_cancellation_share", "final_confirmed", "final_market_quote",
    "future_weighted_market_quote", "future_sold_out", "final_sold_out",
)
