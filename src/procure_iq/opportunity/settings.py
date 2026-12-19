"""Validated screening assumptions; not supplier contract terms."""
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator
import yaml

from procure_iq.core.config import StrictConfig


class OpportunitySettings(StrictConfig):
    scenario_weights: tuple[Decimal, Decimal, Decimal]
    min_expected_incremental_profit: Decimal = Field(ge=0)
    min_expected_incremental_roi: Decimal = Field(ge=0)
    min_median_sell_through: Decimal = Field(ge=0, le=1)
    max_loss_weight: Decimal = Field(ge=0, le=1)
    max_predicted_cancellation_share: Decimal = Field(ge=0, le=1)
    min_risk_adjusted_roi: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def check_weights(self) -> Self:
        if any(w <= 0 for w in self.scenario_weights) or sum(self.scenario_weights) != 1:
            raise ValueError("scenario weights must be positive and sum to one")
        return self


def load_opportunity_settings(path: str | Path) -> OpportunitySettings:
    with Path(path).open(encoding="utf-8") as handle:
        return OpportunitySettings.model_validate(yaml.safe_load(handle))
