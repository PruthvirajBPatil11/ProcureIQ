"""Explicit, validated draft-review policy; never an authorization to trade."""
from decimal import Decimal
from pathlib import Path

from pydantic import Field
import yaml

from procure_iq.core.config import StrictConfig
from procure_iq.data.simulator.storage import json_digest


class PlaybookSettings(StrictConfig):
    quote_review_hours: int = Field(gt=0, le=168)
    service_buffer_hours: int = Field(ge=0, le=168)
    sales_checkpoint_days_before_service: int = Field(gt=0, le=30)
    minimum_sold_share_by_checkpoint: Decimal = Field(gt=0, le=1)
    max_hotel_alternatives: int = Field(ge=0, le=20)
    min_hotel_request_units: int = Field(gt=0)
    top_up_pace_threshold: Decimal = Field(ge=1)

    @property
    def fingerprint(self) -> str:
        return json_digest(self.model_dump(mode="json"))


def load_playbook_settings(path: str | Path) -> PlaybookSettings:
    with Path(path).open(encoding="utf-8") as handle:
        return PlaybookSettings.model_validate(yaml.safe_load(handle))
