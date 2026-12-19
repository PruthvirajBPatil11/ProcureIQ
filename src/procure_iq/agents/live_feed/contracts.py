"""Bounded provider/config and normalized feed contracts, no procurement action."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
import yaml

IST = timezone(timedelta(hours=5, minutes=30))
Provider = Literal["predicthq", "weather"]
RunStatus = Literal["ok", "partial", "failed", "skipped"]
WeatherMode = Literal["demo", "commercial"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class City(Model):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class LiveSettings(Model):
    cities: dict[str, City] = Field(min_length=1, max_length=30)
    radius_km: int = Field(ge=1, le=100)
    event_days: int = Field(ge=1, le=90)
    weather_days: int = Field(ge=1, le=16)
    event_page_size: int = Field(ge=1, le=100)
    event_max_pages: int = Field(ge=1, le=5)
    timeout_seconds: int = Field(ge=2, le=30)
    attempts: int = Field(ge=1, le=3)
    weather_stale_hours: int = Field(ge=1, le=72)
    event_stale_hours: int = Field(ge=1, le=168)
    rain_review_mm: float = Field(gt=0, le=500)
    gust_review_kmh: float = Field(gt=0, le=300)
    local_rank_review: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def city_names(self) -> Self:
        if any(not name.strip() or len(name)>80 for name in self.cities):
            raise ValueError("invalid city name")
        return self


def load_settings(path):
    with open(path, encoding="utf-8") as handle:
        try:
            return LiveSettings.model_validate(yaml.safe_load(handle))
        except yaml.YAMLError:
            raise ValueError("invalid live feed YAML") from None


class Signal(Model):
    provider: Provider
    source_id: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=240)
    category: str = Field(min_length=1, max_length=60)
    starts: date
    ends: date
    priority: Literal["event_review", "weather_review", "monitor"]
    reason: str
    provider_rank: int | None = Field(default=None, ge=0, le=100)
    estimated_attendance: int | None = Field(default=None, ge=0)
    provider_updated_at: datetime | None = None
    weather_code: int | None = Field(default=None, ge=0, le=99)
    precipitation_mm: float | None = Field(default=None, ge=0)
    gust_kmh: float | None = Field(default=None, ge=0)
    source_reference: Literal["https://docs.predicthq.com/api/events/search-events", "https://open-meteo.com/en/docs"]
    # All values are provider assertions or forecast estimates, not independent confirmations.
    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.starts > self.ends:
            raise ValueError("invalid service dates")
        if self.provider_updated_at is not None and self.provider_updated_at.utcoffset()!=timedelta(0):
            raise ValueError("provider updated timestamp must be UTC")
        if self.provider=="weather":
            if (self.priority=="event_review" or self.starts!=self.ends
                    or self.weather_code is None or self.precipitation_mm is None or self.gust_kmh is None
                    or self.provider_rank is not None or self.estimated_attendance is not None
                    or self.source_reference!="https://open-meteo.com/en/docs"):
                raise ValueError("invalid weather record")
        elif (self.priority=="weather_review" or any(x is not None for x in
                  (self.weather_code,self.precipitation_mm,self.gust_kmh))
              or self.source_reference!="https://docs.predicthq.com/api/events/search-events"):
            raise ValueError("invalid event record")
        return self


class StoredSignal(Signal):
    retrieved_at: datetime
    first_seen_at: datetime
    stale: bool
    batch_status: Literal["ok","partial"]


class BatchStatus(Model):
    provider: Provider
    city: str
    last_attempt_at: datetime | None = None
    last_attempt_status: RunStatus | Literal["never"] = "never"
    last_error: str | None = None
    snapshot_at: datetime | None = None
    snapshot_status: Literal["ok","partial"] | None = None
    snapshot_records: int = 0
    rejected_records: int = 0
    stale: bool = True
    weather_mode: WeatherMode | None = None


class LiveView(Model):
    status: Literal["not_initialized","available","no_successful_snapshot"]
    generated_at: datetime
    providers: list[BatchStatus]
    cities: list[str]
    total: int
    offset: int
    limit: int
    records: list[StoredSignal]
    forecasts_modified: Literal[False] = False
    execution_authorized: Literal[False] = False
