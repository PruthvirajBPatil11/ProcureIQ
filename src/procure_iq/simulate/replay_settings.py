"""Bounded, explicit replay and stress assumptions."""
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
import yaml

from procure_iq.core.config import StrictConfig


class ReplaySettings(StrictConfig):
    stress_start: date | None = None
    stress_demand_multiplier: Decimal = Field(default=Decimal(1), ge=0, le=1)
    stress_price_multiplier: Decimal = Field(default=Decimal(1), gt=0, le=1)
    checkpoint_days_before_service: int = Field(default=2, gt=0, le=30)
    minimum_proxy_sell_through: Decimal = Field(default=Decimal(".60"), gt=0, le=1)

    @model_validator(mode="after")
    def validate_stress(self) -> Self:
        if self.stress_start is None and (self.stress_demand_multiplier != 1 or
                                         self.stress_price_multiplier != 1):
            raise ValueError("stress multipliers require a start date")
        return self

    def factors(self, day: date) -> tuple[Decimal, Decimal]:
        if self.stress_start is not None and day >= self.stress_start:
            return self.stress_demand_multiplier, self.stress_price_multiplier
        return Decimal(1), Decimal(1)


def load_replay_settings(path: str | Path) -> ReplaySettings:
    with Path(path).open(encoding="utf-8") as handle:
        return ReplaySettings.model_validate(yaml.safe_load(handle))
