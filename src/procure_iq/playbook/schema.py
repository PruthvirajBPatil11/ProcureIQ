"""Versioned, approval-only procurement playbook contracts."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from procure_iq.core.domain import DomainModel

Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Amount = Annotated[Decimal, Field(ge=0)]
Share = Annotated[Decimal, Field(ge=0, le=1)]


class Lineage(DomainModel):
    plan_id: Hash
    ranking_id: Hash
    forecast_id: Hash
    feature_set_id: Hash
    dataset_id: Hash
    config_hash: Hash
    review_policy_hash: Hash


class ReviewTrigger(DomainModel):
    code: Literal["quote_changed", "quote_ceiling_exceeded", "quote_review_due",
                  "capacity_shortfall", "median_sell_through_below_gate",
                  "cancellation_above_gate", "sales_checkpoint_shortfall",
                  "portfolio_cvar_breach", "realized_loss_limit"]
    metric: str
    operator: Literal["!=", ">", "<", ">="]
    threshold: Decimal | datetime
    unit: Literal["currency_per_unit", "units", "fraction", "currency", "utc_timestamp"]
    evaluate_from: datetime | None = None
    state: Literal["proposed_not_monitored"] = "proposed_not_monitored"
    action: Literal["hold_and_reoptimize", "review_exit_options", "freeze_and_escalate"]
    explanation: str

    @model_validator(mode="after")
    def validate_threshold(self) -> Self:
        if self.unit == "utc_timestamp":
            if not isinstance(self.threshold, datetime) or self.threshold.utcoffset() != timedelta(0):
                raise ValueError("UTC time threshold required")
        elif not isinstance(self.threshold, Decimal) or self.threshold < 0:
            raise ValueError("nonnegative numeric threshold required")
        if self.unit == "fraction" and self.threshold > 1:
            raise ValueError("fraction threshold above one")
        if self.evaluate_from is not None and self.evaluate_from.utcoffset() != timedelta(0):
            raise ValueError("trigger evaluation time must be UTC")
        return self


class Signals(DomainModel):
    demand_net: tuple[Amount, Amount, Amount]
    addressable_units: tuple[int, int, int]
    sale_quotes: tuple[Amount, Amount, Amount]
    cancellation_share: Share
    prior_year_pace_ratio: Amount | None
    known_event_count: int = Field(ge=0)
    current_searches: int = Field(ge=0)
    current_bookings: int = Field(ge=0)
    confirmed_inventory: int = Field(ge=0)
    inventory_capacity: int = Field(gt=0)


class PositionRecommendation(DomainModel):
    row_id: str
    product_id: str
    product_type: Literal["hotel", "flight"]
    city: str
    supplier: str
    route: str | None
    rate_plan: str | None
    departure_hour: int | None = Field(ge=0, le=23)
    service_date: date
    observed_at: datetime
    mode: Literal["pre_buy"] = "pre_buy"
    proposed_units: int = Field(gt=0)
    minimum_lot: int = Field(gt=0)
    remaining_capacity: int = Field(ge=0)
    unit_acquisition_cost: Amount
    financed_unit_cost: Amount
    committed_capital: Amount
    salvage_per_unit: Amount
    acquisition_price_ceiling: Amount | None
    buy_by: datetime | None
    timing_status: Literal["review_window_available", "no_review_window"]
    expected_sale_quote: Amount
    expected_incremental_profit: Decimal
    expected_sell_through: Share
    full_sell_through_scenario_weight: Share
    modeled_loss_scenario_weight: Share
    worst_regime_profit: Decimal
    expected_incremental_roi: Decimal
    signals: Signals
    reason_top_drivers: tuple[str, ...]
    exit_triggers: tuple[ReviewTrigger, ...]
    approval_required: Literal[True] = True

    @model_validator(mode="after")
    def check_position(self) -> Self:
        if not self.minimum_lot <= self.proposed_units <= self.remaining_capacity:
            raise ValueError("position lot or capacity mismatch")
        if self.committed_capital != self.financed_unit_cost * self.proposed_units:
            raise ValueError("position capital mismatch")
        if not 0 <= self.salvage_per_unit <= self.unit_acquisition_cost <= self.financed_unit_cost:
            raise ValueError("position acquisition/finance/salvage mismatch")
        if self.observed_at.utcoffset() != timedelta(0) or self.service_date <= self.observed_at.date():
            raise ValueError("invalid position decision time")
        if self.row_id != f"{self.product_id}:{self.service_date}:{(self.service_date-self.observed_at.date()).days}":
            raise ValueError("position row identity mismatch")
        if (self.buy_by is None) != (self.timing_status == "no_review_window"):
            raise ValueError("timing status mismatch")
        if self.buy_by is not None and (self.buy_by.utcoffset() != timedelta(0)
                or not self.observed_at < self.buy_by or self.buy_by.date() >= self.service_date):
            raise ValueError("buy-by outside review window")
        if self.product_type == "hotel" and not self.rate_plan:
            raise ValueError("hotel rate plan missing")
        if self.product_type == "flight" and (not self.route or self.departure_hour is None):
            raise ValueError("flight route or departure missing")
        if self.signals.confirmed_inventory + self.remaining_capacity != self.signals.inventory_capacity:
            raise ValueError("observed capacity reconciliation mismatch")
        return self


class HotelAlternative(DomainModel):
    row_id: str
    product_id: str
    supplier: str
    city: str
    service_date: date
    rate_plan: str
    indicative_request_units: int = Field(gt=0)
    modes_to_inquire_about: tuple[Literal["allotment", "top_up"], ...]
    prior_year_pace_ratio: Amount | None
    cancellation_share: Share
    status: Literal["supplier_terms_unconfirmed"] = "supplier_terms_unconfirmed"
    reason: str


class Comparator(DomainModel):
    kind: Literal["constrained_roi_greedy", "no_pre_buy"]
    positions: int = Field(ge=0)
    units: int = Field(ge=0)
    capital_used: Amount
    expected_incremental_profit: Decimal
    modeled_cvar_loss: Amount
    worst_regime_profit: Decimal
    note: str


class RiskSummary(DomainModel):
    cvar_alpha: Share
    modeled_cvar_loss: Amount
    stop_loss_target: Amount
    modeled_headroom: Amount
    worst_regime_profit: Decimal
    worst_modeled_loss: Amount
    risk_aversion: Amount
    unique_regimes: int = Field(gt=0)
    weighted_scenarios: int = Field(gt=0)
    portfolio_triggers: tuple[ReviewTrigger, ...]
    live_stop_loss_enforced: Literal[False] = False


class PlaybookDocument(DomainModel):
    schema_version: Literal[1] = 1
    provenance: Literal["synthetic_not_tbo"] = "synthetic_not_tbo"
    status: Literal["draft_review_only", "no_prebuy_selected"]
    decision_scope: Literal["one_independent_cutoff_no_existing_positions"]
    execution_authorized: Literal[False] = False
    generated_at: datetime
    observed_at: datetime
    budget: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    risk_profile: Literal["conservative", "balanced", "aggressive"]
    solver_status: str
    solver_gap: float | None = Field(ge=0)
    capital_used: Amount
    unspent_capital: Amount
    capital_by_type: dict[str, Amount]
    expected_incremental_profit: Decimal
    objective: Decimal
    regime_profits: dict[str, Decimal]
    exposures: dict[str, Amount]
    exposure_limits: dict[str, Amount]
    max_active_positions: int = Field(gt=0)
    risk: RiskSummary
    positions: tuple[PositionRecommendation, ...]
    alternative_portfolios: tuple[Comparator, ...]
    hotel_alternatives: tuple[HotelAlternative, ...]
    approval_checklist: tuple[str, ...]
    assumptions: tuple[str, ...]
    data_sources: tuple[str, ...]
    lineage: Lineage

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        if self.generated_at.utcoffset() != timedelta(0) or self.observed_at.utcoffset() != timedelta(0):
            raise ValueError("timestamps must be UTC")
        if self.generated_at < self.observed_at:
            raise ValueError("generation predates source cutoff")
        if bool(self.positions) != (self.status == "draft_review_only"):
            raise ValueError("playbook status mismatch")
        if len(self.positions) > self.max_active_positions or len({p.row_id for p in self.positions}) != len(self.positions):
            raise ValueError("duplicate or excessive positions")
        if any(p.observed_at != self.observed_at for p in self.positions):
            raise ValueError("mixed position cutoffs")
        if self.capital_used != sum((p.committed_capital for p in self.positions), Decimal(0)):
            raise ValueError("playbook capital mismatch")
        if self.capital_used + self.unspent_capital != self.budget:
            raise ValueError("budget mismatch")
        if self.expected_incremental_profit != sum((p.expected_incremental_profit for p in self.positions), Decimal(0)):
            # Inputs may have repeating decimal scenario weights. The source verification
            # checks exact portfolio aggregate; allow only sub-cent representation noise.
            if abs(self.expected_incremental_profit-sum(p.expected_incremental_profit for p in self.positions)) >= Decimal(".000001"):
                raise ValueError("position profit mismatch")
        if self.capital_by_type != {k:sum((p.committed_capital for p in self.positions if p.product_type == k),Decimal(0))
                                    for k in ("hotel","flight")}:
            raise ValueError("product mix mismatch")
        if self.risk.modeled_cvar_loss + self.risk.modeled_headroom != self.risk.stop_loss_target:
            raise ValueError("modeled risk limit mismatch")
        if not self.regime_profits or min(self.regime_profits.values()) != self.risk.worst_regime_profit:
            raise ValueError("worst regime mismatch")
        if max(Decimal(0),-self.risk.worst_regime_profit) != self.risk.worst_modeled_loss:
            raise ValueError("worst modeled loss mismatch")
        if any(v > self.exposure_limits[k.split(":",1)[0]] for k,v in self.exposures.items()):
            raise ValueError("exposure breached")
        return self
