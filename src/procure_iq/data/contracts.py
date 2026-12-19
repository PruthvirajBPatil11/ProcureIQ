"""Versioned data contracts for observable market events and separate oracle outcomes."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from procure_iq.core.domain import ProductType


class DataModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class InventoryItem(DataModel):
    product_id: str
    product_type: ProductType
    city: str
    supplier: str
    capacity: int = Field(gt=0)
    base_price: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    rate_plan: str | None = None
    route: str | None = None
    departure_hour: int | None = Field(default=None, ge=0, le=23)

    @model_validator(mode="after")
    def validate_kind(self) -> Self:
        if self.product_type == ProductType.HOTEL and not self.rate_plan:
            raise ValueError("hotel requires rate plan")
        if self.product_type == ProductType.FLIGHT and (
            not self.route or self.departure_hour is None
        ):
            raise ValueError("flight requires route and departure")
        return self


class BookingRecord(DataModel):
    """Canonical accepted booking or cancellation batch, observed at booking_ts."""

    record_id: str
    product_id: str
    product_type: ProductType
    city: str
    supplier: str
    stay_date: date
    booking_ts: datetime
    lead_days: int = Field(ge=0)
    units: int = Field(gt=0)
    price: Decimal = Field(gt=0)
    cancelled: bool
    sold_out_flag: bool
    channel: Literal["agent", "direct"]
    agent_id: str | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    provenance: Literal["synthetic"] = "synthetic"

    @model_validator(mode="after")
    def validate_time_and_channel(self) -> Self:
        if self.booking_ts.utcoffset() is None:
            raise ValueError("booking_ts must be timezone-aware")
        if (self.stay_date - self.booking_ts.date()).days != self.lead_days:
            raise ValueError("lead_days inconsistent with dates")
        if (self.channel == "agent") != bool(self.agent_id):
            raise ValueError("agent_id must only be populated for agent records")
        return self


class MarketObservation(DataModel):
    """Observable checkpoint; no latent demand/ground truth field."""

    product_id: str
    product_type: ProductType
    city: str
    stay_date: date
    observed_at: datetime
    lead_days: int = Field(ge=0)
    capacity: int = Field(gt=0)
    starting_confirmed: int = Field(ge=0)
    cancellations: int = Field(ge=0)
    bookings: int = Field(ge=0)
    confirmed: int = Field(ge=0)
    searches: int = Field(ge=0)
    market_price: Decimal = Field(gt=0)
    supplier_price: Decimal = Field(gt=0)
    sold_out_flag: bool
    known_event_ids: str = ""
    currency: str
    provenance: Literal["synthetic"] = "synthetic"

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        if self.observed_at.utcoffset() is None:
            raise ValueError("observation time must be timezone-aware")
        if (self.stay_date - self.observed_at.date()).days != self.lead_days:
            raise ValueError("observation lead mismatch")
        if self.cancellations > self.starting_confirmed:
            raise ValueError("cannot cancel unconfirmed inventory")
        if self.starting_confirmed > self.capacity:
            raise ValueError("starting inventory exceeds capacity")
        if self.confirmed != self.starting_confirmed - self.cancellations + self.bookings:
            raise ValueError("inventory not reconciled")
        if self.confirmed > self.capacity:
            raise ValueError("capacity exceeded")
        if self.sold_out_flag != (self.confirmed == self.capacity):
            raise ValueError("sold-out flag inconsistent")
        return self


class OracleOutcome(DataModel):
    """Simulator-only target. Never use as a model input or API market signal."""

    product_id: str
    stay_date: date
    observed_at: datetime
    requested_units: int = Field(ge=0)
    accepted_units: int = Field(ge=0)
    rejected_units: int = Field(ge=0)

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        if self.requested_units != self.accepted_units + self.rejected_units:
            raise ValueError("oracle demand mismatch")
        return self


class MarketEvent(DataModel):
    event_id: str
    city: str
    kind: Literal["scheduled_surge", "weather_disruption"]
    starts: date
    ends: date
    known_at: datetime
    demand_multiplier: float = Field(gt=0)
    price_multiplier: float = Field(gt=0)
    provenance: Literal["synthetic"] = "synthetic"

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        if self.starts > self.ends or self.known_at.utcoffset() is None:
            raise ValueError("invalid event interval/timezone")
        return self


class ContractTerms(DataModel):
    product_id: str
    mode: Literal["pre_buy", "allotment", "top_up"]
    min_lot: int = Field(gt=0)
    advance_payment_share: Decimal = Field(ge=0, le=1)
    salvage_share: Decimal = Field(ge=0, le=1)
    release_days: int = Field(ge=0)
    provenance: Literal["synthetic"] = "synthetic"
