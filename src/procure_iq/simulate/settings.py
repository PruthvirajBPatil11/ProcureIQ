"""Backtesting assumptions, separate from the market generator and risk profile."""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
import yaml

from procure_iq.core.config import StrictConfig

PolicyName = Literal["no_prebuy", "last_year_same", "buy_all_hot", "random", "oracle_reference"]


class BacktestSettings(StrictConfig):
    evaluation_days: int = Field(gt=0)
    decision_lead_days: int = Field(gt=0)
    comparison_lag_days: int = Field(gt=0)
    growth_multiplier: float = Field(gt=0)
    addressable_share: float = Field(gt=0, le=1)
    sale_quote_multiplier: float = Field(gt=0, le=1)
    commission_rate: float = Field(ge=0, lt=1)
    prebuy_discount: float = Field(ge=0, lt=1)
    hot_occupancy_threshold: float = Field(ge=0, le=1)
    hot_event_signal: bool
    random_seed: int = Field(ge=0)
    policies: tuple[PolicyName, ...]

    @model_validator(mode="after")
    def validate_comparison(self) -> Self:
        if self.comparison_lag_days <= self.decision_lead_days:
            raise ValueError("comparison service date must precede decision")
        if not self.policies or len(set(self.policies)) != len(self.policies):
            raise ValueError("policies must be nonempty and unique")
        if "no_prebuy" not in self.policies:
            raise ValueError("no_prebuy comparison is mandatory")
        return self


def load_backtest_settings(path: str | Path) -> BacktestSettings:
    with Path(path).open(encoding="utf-8") as stream:
        return BacktestSettings.model_validate(yaml.safe_load(stream))
