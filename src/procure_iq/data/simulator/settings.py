"""Validated simulator assumptions, separate from operational risk policy."""

from datetime import date
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
import yaml

from procure_iq.core.config import StrictConfig


class SimulatorSettings(StrictConfig):
    as_of: date
    cities: tuple[str, ...]
    hotels_per_city: int = Field(gt=0)
    hotel_rate_plans: tuple[str, ...]
    routes: tuple[tuple[str, str], ...]
    departure_hours: tuple[int, ...]
    hotel_capacity: int = Field(gt=0)
    flight_capacity: int = Field(gt=0)
    hotel_base_price: float = Field(gt=0)
    flight_base_price: float = Field(gt=0)
    tier_price_factors: tuple[float, ...]
    rate_plan_price_factors: tuple[float, ...]
    base_demand_ratio: float = Field(gt=0)
    season_amplitude: float = Field(ge=0, lt=1)
    weekend_hotel_multiplier: float = Field(gt=0)
    weekend_flight_multiplier: float = Field(gt=0)
    lead_days: tuple[int, ...]
    lead_weights: tuple[float, ...]
    agent_share: float = Field(ge=0, le=1)
    cancel_agent_probability: float = Field(ge=0, le=1)
    cancel_direct_probability: float = Field(ge=0, le=1)
    scarcity_price_gain: float = Field(ge=0)
    hotel_lead_gain: float = Field(ge=0)
    flight_lead_gain: float = Field(ge=0)
    flight_calibration_max_gain: float = Field(ge=0)
    lead_decay_days: float = Field(gt=0)
    price_elasticity: float = Field(ge=0)
    supplier_cost_share: float = Field(gt=0, le=1)
    search_multiplier: float = Field(ge=1)
    scheduled_announcement_days: int = Field(ge=0)
    surprise_announcement_days: int = Field(ge=0)
    event_every_days: int = Field(gt=0)
    event_duration_days: int = Field(gt=0)
    event_demand_multiplier: float = Field(gt=1)
    event_price_multiplier: float = Field(ge=1)
    weather_demand_multiplier: float = Field(gt=0, le=1)
    weather_price_multiplier: float = Field(gt=0, le=1)
    weather_every_n_events: int = Field(gt=0)
    max_event_multiplier: float = Field(ge=1)
    prebuy_salvage_share: float = Field(ge=0, le=1)
    allotment_release_days: int = Field(ge=0)

    @model_validator(mode="after")
    def check_dimensions(self) -> Self:
        if not self.cities or len(set(self.cities)) != len(self.cities):
            raise ValueError("cities must be nonempty and unique")
        if not self.hotel_rate_plans or len(set(self.hotel_rate_plans)) != len(
            self.hotel_rate_plans
        ):
            raise ValueError("rate plans must be nonempty and unique")
        if len(self.rate_plan_price_factors) != len(self.hotel_rate_plans):
            raise ValueError("rate plan factors must match rate plans")
        if len(self.tier_price_factors) != self.hotels_per_city:
            raise ValueError("tier factors must match hotels per city")
        if any(x <= 0 for x in self.tier_price_factors + self.rate_plan_price_factors):
            raise ValueError("price factors must be positive")
        if not self.routes or len(set(self.routes)) != len(self.routes):
            raise ValueError("routes must be nonempty and unique")
        if any(a == b or a not in self.cities or b not in self.cities for a, b in self.routes):
            raise ValueError("invalid flight routes")
        if len(self.departure_hours) < 2 or len(set(self.departure_hours)) != len(
            self.departure_hours
        ) or any(not 1 <= h <= 23 for h in self.departure_hours):
            raise ValueError("routes require at least two distinct departure hours")
        if len(self.lead_days) < 2 or self.lead_days[-1] != 0 or any(
            a <= b for a, b in zip(self.lead_days, self.lead_days[1:])
        ):
            raise ValueError("lead_days must be strictly decreasing to zero")
        if len(self.lead_days) != len(self.lead_weights) or any(
            x < 0 for x in self.lead_weights
        ) or abs(sum(self.lead_weights) - 1.0) > 1e-8:
            raise ValueError("lead weights must be nonnegative and sum to one")
        return self


def load_simulator_settings(path: str | Path) -> SimulatorSettings:
    with Path(path).open(encoding="utf-8") as stream:
        return SimulatorSettings.model_validate(yaml.safe_load(stream))
