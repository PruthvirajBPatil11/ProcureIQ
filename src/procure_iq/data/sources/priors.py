"""Summarize licensed local benchmarks; no source data embedded in code."""

from hashlib import sha256
from pathlib import Path
from math import exp
from statistics import median
from collections import defaultdict

from pydantic import Field, model_validator
from typing import Self

from procure_iq.data.contracts import DataModel
from procure_iq.data.sources.hotel_bookings import read_hotel_bookings
from procure_iq.data.sources.flights import read_flight_quotes
from procure_iq.data.simulator.settings import SimulatorSettings


def hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class Calibration(DataModel):
    hotel_rows: int = Field(ge=0)
    hotel_sha256: str | None = None
    hotel_leads: tuple[int, ...]
    hotel_lead_weights: tuple[float, ...] | None = None
    hotel_cancellation_rate: float | None = Field(default=None, ge=0, le=1)
    flight_rows: int = Field(ge=0)
    flight_sha256: str | None = None
    flight_economy_near_far_ratio: float | None = Field(default=None, gt=0)
    license_review_attested: bool

    @model_validator(mode="after")
    def check_provenance(self) -> Self:
        if not self.license_review_attested:
            raise ValueError("local source use must be license-reviewed")
        if self.hotel_rows and not self.hotel_sha256:
            raise ValueError("missing hotel source hash")
        if self.flight_rows and not self.flight_sha256:
            raise ValueError("missing flight source hash")
        if self.hotel_lead_weights is not None:
            if not self.hotel_rows or len(self.hotel_leads) != len(self.hotel_lead_weights):
                raise ValueError("hotel weights must match populated lead buckets")
            if any(x < 0 for x in self.hotel_lead_weights) or abs(
                sum(self.hotel_lead_weights) - 1
            ) > 1e-8:
                raise ValueError("invalid hotel weights")
        return self


def calibrate(
    settings: SimulatorSettings, hotel: Path | None = None, flight: Path | None = None,
    *, license_reviewed: bool,
) -> Calibration:
    if not license_reviewed or (hotel is None and flight is None):
        raise ValueError("provide at least one local source and attest license review")
    hotel_n = hotel_cancel = flight_n = 0
    counts = [0] * len(settings.lead_days)
    fare_groups = defaultdict(lambda: [[], []])
    if hotel is not None:
        for row in read_hotel_bookings(hotel):
            hotel_n += 1
            hotel_cancel += int(row.cancelled)
            i = min(range(len(counts)), key=lambda x: abs(settings.lead_days[x] - row.lead_days))
            counts[i] += 1
        if not hotel_n:
            raise ValueError("empty hotel dataset")
    if flight is not None:
        for row in read_flight_quotes(flight):
            flight_n += 1
            if row.travel_class.casefold() == "economy":
                # Near/far thresholds come from configured lead buckets.
                key = (row.airline, row.source_city, row.destination_city, row.departure_category)
                if row.days_left <= settings.lead_days[-2]:
                    fare_groups[key][0].append(row.price_inr)
                elif row.days_left >= settings.lead_days[1]:
                    fare_groups[key][1].append(row.price_inr)
        if not flight_n:
            raise ValueError("empty flight dataset")
    ratios = [median(near) / median(far) for near, far in fare_groups.values() if near and far]
    ratio = float(median(ratios)) if ratios else None
    return Calibration(
        hotel_rows=hotel_n, hotel_sha256=hash_file(hotel) if hotel else None,
        hotel_leads=settings.lead_days,
        hotel_lead_weights=tuple(n / hotel_n for n in counts) if hotel_n else None,
        hotel_cancellation_rate=hotel_cancel / hotel_n if hotel_n else None,
        flight_rows=flight_n, flight_sha256=hash_file(flight) if flight else None,
        flight_economy_near_far_ratio=ratio, license_review_attested=True,
    )


def hotel_weights(
    settings: SimulatorSettings, calibration: Calibration | None
) -> tuple[float, ...]:
    if calibration is None or calibration.hotel_lead_weights is None:
        return settings.lead_weights
    if calibration.hotel_leads != settings.lead_days:
        raise ValueError("hotel calibration lead settings mismatch")
    return calibration.hotel_lead_weights

def effective_settings(settings: SimulatorSettings, calibration: Calibration | None) -> SimulatorSettings:
    """Approximate a lead-time shape from matched near/far fare ratios, not absolute prices."""
    if calibration is None:
        return settings
    if calibration.hotel_leads != settings.lead_days:
        raise ValueError("calibration lead settings mismatch")
    ratio = calibration.flight_economy_near_far_ratio
    if ratio is None:
        return settings
    near = exp(-settings.lead_days[-2] / settings.lead_decay_days)
    far = exp(-settings.lead_days[1] / settings.lead_decay_days)
    denominator = near - ratio * far
    gain = (ratio - 1) / denominator if denominator > 0 else settings.flight_calibration_max_gain
    gain = min(settings.flight_calibration_max_gain, max(0.0, gain))
    return SimulatorSettings.model_validate(settings.model_dump() | {"flight_lead_gain": gain})
