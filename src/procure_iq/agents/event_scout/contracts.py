"""Typed, non-executing event review contracts."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class ScoutModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ScoutSettings(ScoutModel):
    lookahead_days: int = Field(default=45, ge=1, le=180)
    surge_demand_ratio: Decimal = Field(default=Decimal("1.5"), gt=1, le=10)
    surge_price_ratio: Decimal = Field(default=Decimal("1.2"), gt=1, le=10)
    disruption_demand_ratio: Decimal = Field(default=Decimal("0.75"), gt=0, lt=1)
    disruption_price_ratio: Decimal = Field(default=Decimal("0.9"), gt=0, lt=1)
    preview_rows: int = Field(default=8, ge=1, le=20)


def load_settings(path):
    with open(path, encoding="utf-8") as handle:
        return ScoutSettings.model_validate(yaml.safe_load(handle))


class Notice(ScoutModel):
    """Operator assertion; URLs and timestamps are never independently authenticated."""
    notice_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    title: str = Field(min_length=1, max_length=160)
    city: str = Field(min_length=1, max_length=80)
    kind: Literal["conference", "festival", "sports", "transport_disruption", "weather", "other"]
    starts: date
    ends: date
    published_at: datetime
    first_seen_at: datetime
    source_url: HttpUrl

    @model_validator(mode="after")
    def interval(self) -> Self:
        if (self.published_at.utcoffset() != timedelta(0)
                or self.first_seen_at.utcoffset() != timedelta(0)
                or self.published_at > self.first_seen_at
                or self.starts > self.ends
                or self.source_url.username or self.source_url.password):
            raise ValueError("invalid source timestamp, event interval or URL credentials")
        if (self.ends - self.starts).days > 365:
            raise ValueError("notice duration must not exceed 366 calendar days")
        return self


class Match(ScoutModel):
    row_id: str
    product_id: str
    product_type: Literal["hotel", "flight"]
    service_date: date
    rank: int | None
    qualified: bool
    demand_p50: Decimal
    price_p50: Decimal
    market_quote: Decimal


class EventSignal(ScoutModel):
    event_id: str
    title: str
    city: str
    kind: str
    starts: date
    ends: date
    known_at: datetime
    published_at: datetime | None
    source_url: str | None
    provenance: Literal["synthetic", "operator_asserted_unverified"]
    demand_multiplier: Decimal | None
    price_multiplier: Decimal | None
    priority: Literal["disruption_review", "surge_review", "monitor", "unverified_notice"]
    reason: str
    affected_rows: int
    qualified_rows: int
    hotel_rows: int
    flight_rows: int
    preview: list[Match]
    confidence: None = None


class Snapshot(ScoutModel):
    as_of: date
    lookahead_days: int
    currency: str
    events: list[EventSignal]
    unique_affected_rows: int
    unique_qualified_rows: int
    candidate_count: int


class EventView(Snapshot):
    scout_id: str
    ranking_id: str
    dataset_id: str
    execution_authorized: Literal[False] = False
    forecasts_modified: Literal[False] = False
