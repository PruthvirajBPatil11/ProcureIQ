
"""Shared domain contracts; money represented by Decimal at system boundaries."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProductType(StrEnum):
    HOTEL = "hotel"
    FLIGHT = "flight"


class SupplyMode(StrEnum):
    ALLOTMENT = "allotment"
    TOP_UP = "top_up"
    PRE_BUY = "pre_buy"


class DomainModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Product(DomainModel):
    product_id: str = Field(min_length=1)
    product_type: ProductType
    city: str = Field(min_length=1)
    supplier: str = Field(min_length=1)
    service_date: date
    rate_plan: str | None = None
    route: str | None = None
    departure_at: datetime | None = None

    @model_validator(mode="after")
    def validate_granularity(self) -> Self:
        if self.product_type == ProductType.HOTEL and not self.rate_plan:
            raise ValueError("hotel products require a rate plan")
        if self.product_type == ProductType.FLIGHT:
            if not self.route or self.departure_at is None:
                raise ValueError("flight products require a route and departure time")
            if self.departure_at.tzinfo is None or self.departure_at.utcoffset() is None:
                raise ValueError("departure time must be timezone-aware")
        return self


class Opportunity(DomainModel):
    opportunity_id: str = Field(min_length=1)
    product: Product
    mode: SupplyMode
    unit_cost: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    min_lot: int = Field(ge=1)
    max_units: int = Field(ge=1)
    buy_by: date
    salvage_per_unit: Decimal = Field(ge=0, default=Decimal(0))

    @model_validator(mode="after")
    def check_terms(self) -> Self:
        if self.min_lot > self.max_units:
            raise ValueError("minimum lot exceeds capacity")
        if self.buy_by > self.product.service_date:
            raise ValueError("buy-by date is after service date")
        if self.salvage_per_unit > self.unit_cost:
            raise ValueError("salvage cannot exceed purchase cost")
        return self


class Scenario(DomainModel):
    scenario_id: str = Field(min_length=1)
    opportunity_id: str = Field(min_length=1)
    demand_units: int = Field(ge=0)
    sell_price: Decimal = Field(ge=0)


class Position(DomainModel):
    opportunity_id: str
    units: int = Field(gt=0)
    committed_capital: Decimal = Field(ge=0)


class Playbook(DomainModel):
    """Initial result envelope; enriched with detailed evidence in Phase 7."""

    budget: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    positions: tuple[Position, ...]
    capital_used: Decimal = Field(ge=0)
    expected_profit: Decimal
    stop_loss: Decimal = Field(ge=0)
    config_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def check_budget(self) -> Self:
        capital = sum((p.committed_capital for p in self.positions), Decimal(0))
        if capital != self.capital_used or capital > self.budget:
            raise ValueError("position capital must reconcile within budget")
        if len({p.opportunity_id for p in self.positions}) != len(self.positions):
            raise ValueError("duplicate positions")
        if self.stop_loss > self.budget:
            raise ValueError("stop-loss target exceeds budget")
        return self
