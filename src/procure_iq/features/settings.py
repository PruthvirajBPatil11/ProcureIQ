"""Configuration for the point-in-time feature dataset and chronological splits."""

from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
import yaml

from procure_iq.core.config import StrictConfig


class FeatureSettings(StrictConfig):
    comparison_lag_days: int = Field(gt=0)
    rolling_windows_days: tuple[int, int]
    validation_days: int = Field(gt=0)
    test_days: int = Field(gt=0)

    @model_validator(mode="after")
    def check_windows(self) -> Self:
        short, long = self.rolling_windows_days
        if not 0 < short < long:
            raise ValueError("rolling windows must be positive and ascending")
        return self


def load_feature_settings(path: str | Path) -> FeatureSettings:
    with Path(path).open(encoding="utf-8") as handle:
        return FeatureSettings.model_validate(yaml.safe_load(handle))
