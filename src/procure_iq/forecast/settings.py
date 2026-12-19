"""Explicit forecast training and calibration settings."""
from pathlib import Path

from pydantic import Field
import yaml

from procure_iq.core.config import StrictConfig


class ForecastSettings(StrictConfig):
    seed: int = Field(ge=0)
    threads: int = Field(ge=1, le=32)
    max_iter: int = Field(gt=0)
    max_leaf_nodes: int = Field(ge=2)
    min_samples_leaf: int = Field(ge=2)
    learning_rate: float = Field(gt=0, le=1)
    l2_regularization: float = Field(ge=0)
    calibration_fraction: float = Field(gt=0, lt=1)
    calibration_min_rows_per_lead: int = Field(gt=0)
    interval_coverage: float = Field(gt=0, lt=1)
    walk_forward_folds: int = Field(ge=0, le=10)
    walk_forward_days: int = Field(gt=0)
    walk_forward_max_iter: int = Field(gt=0)


def load_forecast_settings(path: str | Path) -> ForecastSettings:
    with Path(path).open(encoding="utf-8") as handle:
        return ForecastSettings.model_validate(yaml.safe_load(handle))
