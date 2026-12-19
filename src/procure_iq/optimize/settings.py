"""Strict portfolio-specific settings."""
from decimal import Decimal
from pathlib import Path
from typing import Self

import yaml
from pydantic import Field, model_validator

from procure_iq.core.config import StrictConfig


class OptimizerSettings(StrictConfig):
    max_supplier_share: Decimal = Field(gt=0, le=1)
    max_route_share: Decimal = Field(gt=0, le=1)
    solver_time_limit_seconds: float = Field(gt=0, le=300)
    mip_relative_gap: float = Field(ge=0, le=0.05)
    budget_multipliers: tuple[Decimal, ...]

    @model_validator(mode="after")
    def validate_sweep(self) -> Self:
        values = self.budget_multipliers
        if not values or len(values) > 20 or tuple(sorted(set(values))) != values:
            raise ValueError("budget multipliers must be unique, increasing, and nonempty")
        if any(v <= 0 for v in values) or Decimal(1) not in values:
            raise ValueError("budget multipliers must be positive and include 1")
        return self


def load_optimizer_settings(path: str | Path) -> OptimizerSettings:
    with Path(path).open(encoding="utf-8") as handle:
        return OptimizerSettings.model_validate(yaml.safe_load(handle))
