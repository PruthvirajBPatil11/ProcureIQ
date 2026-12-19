"""Public API contracts: bounded simulation requests and verified read models."""
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from procure_iq.playbook.schema import PlaybookDocument
from procure_iq.explain.decisions import PortfolioExplanation

Profile = Literal["conservative", "balanced", "aggressive"]
ReplayName = Literal["standard", "small", "stress", "greedy"]


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    budget: Decimal = Field(ge=1, le=10_000_000, max_digits=10, decimal_places=2)
    risk_profile: Profile = "balanced"
    as_of: date


class OpportunityRow(BaseModel):
    row_id: str
    product_id: str
    product_type: Literal["hotel", "flight"]
    city: str
    supplier: str
    route: str | None
    rate_plan: str | None
    observed_at: str
    service_date: date
    lead_days: int
    rank: int | None
    qualified: bool
    reasons: str
    remaining_capacity: int
    known_event_count: int
    evaluated_units: int
    min_lot: int
    max_units: int
    financed_unit_cost: Decimal
    salvage_per_unit: Decimal
    addressable_p50: int
    sale_p50: Decimal
    median_sell_through: Decimal | None
    demand_p10: Decimal
    demand_p50: Decimal
    demand_p90: Decimal
    price_p10: Decimal
    price_p50: Decimal
    price_p90: Decimal
    cancellation_share: Decimal
    supplier_quote: Decimal
    market_quote: Decimal
    expected_incremental_profit: Decimal | None
    expected_incremental_roi: Decimal | None
    loss_weight: Decimal | None
    risk_adjusted_roi: Decimal | None


class OpportunityPage(BaseModel):
    ranking_id: str
    as_of: date
    currency: str
    ranking_profile: Profile
    total: int
    offset: int
    limit: int
    rows: list[OpportunityRow]


class ForecastView(BaseModel):
    ranking_id: str
    currency: str
    selected: OpportunityRow
    history: list[OpportunityRow]


class PlanView(BaseModel):
    run_id: str
    plan_id: str
    playbook_id: str
    solver_status: str
    greedy_expected_incremental_profit: Decimal
    playbook: PlaybookDocument
    download_url: str
    execution_authorized: Literal[False] = False
    explanation: PortfolioExplanation | None = None


class ReplayView(BaseModel):
    scenario: ReplayName
    replay_id: str
    summary: dict
    daily: list[dict]
    trades: list[dict]
    events: list[dict]
    semantic_reconciled: Literal[True] = True
    execution_authorized: Literal[False] = False
