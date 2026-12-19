
"""Typed configuration and stable configuration fingerprints."""

from decimal import Decimal
import hashlib
import json
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictConfig(BaseModel):
    """Reject unknown keys so configuration typos fail early."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ProjectConfig(StrictConfig):
    name: str = Field(min_length=1)
    phase: int = Field(ge=0, le=14)


class DataConfig(StrictConfig):
    source: str = Field(min_length=1)
    seed: int = Field(ge=0)
    history_months: int = Field(gt=0)
    horizon_days: int = Field(gt=0)


class ForecastConfig(StrictConfig):
    demand: str = Field(min_length=1)
    price: str = Field(min_length=1)
    cancellation: str = Field(min_length=1)
    quantiles: tuple[float, ...]

    @field_validator("quantiles")
    @classmethod
    def validate_quantiles(cls, values: tuple[float, ...]) -> tuple[float, ...]:
        if not values or any(not 0 < v < 1 for v in values):
            raise ValueError("quantiles must be strictly between 0 and 1")
        if tuple(sorted(set(values))) != values:
            raise ValueError("quantiles must be distinct and increasing")
        return values


class OptimizeConfig(StrictConfig):
    method: str = Field(min_length=1)
    scenarios: int = Field(gt=0)
    alpha: float = Field(gt=0, lt=1)
    max_active_positions: int = Field(gt=0)
    annual_cost_of_capital: float = Field(ge=0)
    max_city_share: float = Field(gt=0, le=1)


class RiskConfig(StrictConfig):
    profile: Literal["conservative", "balanced", "aggressive"]
    stop_loss_pct_of_budget: Decimal = Field(ge=0, le=100)
    min_lot_hotel: int = Field(gt=0)
    min_lot_flight: int = Field(gt=0)
    risk_aversion: float = Field(ge=0)


class BudgetConfig(StrictConfig):
    amount: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class AppConfig(StrictConfig):
    schema_version: Literal[1]
    project: ProjectConfig
    data: DataConfig
    forecast: ForecastConfig
    optimize: OptimizeConfig
    risk: RiskConfig
    budget: BudgetConfig

    @model_validator(mode="after")
    def validate_history(self) -> Self:
        if self.data.history_months < 12:
            raise ValueError("at least 12 months required for seasonal comparisons")
        return self

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @property
    def stop_loss_amount(self) -> Decimal:
        return self.budget.amount * self.risk.stop_loss_pct_of_budget / Decimal(100)


def load_config(path: str | Path, risk_profile: str | Path | None = None) -> AppConfig:
    """Load typed YAML; optionally replace risk policy with a validated profile."""
    with Path(path).open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("configuration must be a YAML mapping")
    if risk_profile is not None:
        with Path(risk_profile).open(encoding="utf-8") as handle:
            raw["risk"] = RiskConfig.model_validate(yaml.safe_load(handle)).model_dump()
    return AppConfig.model_validate(raw)
