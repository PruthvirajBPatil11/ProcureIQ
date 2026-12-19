"""Translate a deeply verified, frozen portfolio into a review-only playbook."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path

from procure_iq.core.config import AppConfig
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity
from procure_iq.opportunity.scoring import floor_units, score_opportunity
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.optimize.budget_sweep import with_budget
from procure_iq.optimize.constraints import group_limits
from procure_iq.optimize.scenarios import market_regimes, mean
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.pipelines.plan import validate_snapshot, verify_plan
from procure_iq.playbook.schema import (
    Comparator, HotelAlternative, Lineage, PlaybookDocument, PositionRecommendation,
    ReviewTrigger, RiskSummary, Signals,
)
from procure_iq.playbook.settings import PlaybookSettings
from procure_iq.simulate.contracts import decimal
from procure_iq.simulate.settings import BacktestSettings

ZERO = Decimal(0)


def utc_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=timezone.utc)


def review_window(cutoff: datetime, service_date: date,
                  settings: PlaybookSettings) -> datetime | None:
    """Illustrative quote recheck deadline, capped before service-date start."""
    service_bound = utc_start(service_date) - max(timedelta(seconds=1),
                                                  timedelta(hours=settings.service_buffer_hours))
    deadline = min(cutoff + timedelta(hours=settings.quote_review_hours), service_bound)
    return deadline if deadline > cutoff else None


def checkpoint(cutoff: datetime, service_date: date,
               settings: PlaybookSettings) -> datetime | None:
    """A calendar-day checkpoint after observation, strictly before service."""
    day = max(cutoff.date()+timedelta(days=1),
              service_date-timedelta(days=settings.sales_checkpoint_days_before_service))
    return utc_start(day) if day < service_date else None


def rule(code, metric, operator, threshold, unit, action, explanation, *, evaluate_from=None):
    return ReviewTrigger(code=code, metric=metric, operator=operator, threshold=threshold,
                         unit=unit, action=action, explanation=explanation,
                         evaluate_from=evaluate_from)


def position_triggers(o: ObservedOpportunity, row: dict, screening: OpportunitySettings,
                      settings: PlaybookSettings, deadline: datetime | None) -> tuple[ReviewTrigger, ...]:
    q = row["units"]
    gates = [
        rule("quote_changed", "unit_acquisition_cost", "!=", decimal(row["unit_cost"]),
             "currency_per_unit", "hold_and_reoptimize",
             "Any revised acquisition quote invalidates the frozen financial checks."),
        rule("quote_review_due", "current_time", ">=", deadline or o.observed_at, "utc_timestamp",
             "hold_and_reoptimize", "Refresh the quote and inventory; this is a policy deadline, not supplier validity."),
        rule("capacity_shortfall", "remaining_capacity", "<", Decimal(q), "units",
             "hold_and_reoptimize", "Verify availability and integer lot before considering commitment."),
        rule("median_sell_through_below_gate", "projected_median_sell_through", "<",
             screening.min_median_sell_through, "fraction", "hold_and_reoptimize",
             "Recompute addressable net demand divided by proposed inventory, capped at one."),
        rule("cancellation_above_gate", "projected_cancellation_share", ">",
             screening.max_predicted_cancellation_share, "fraction", "hold_and_reoptimize",
             "Refresh the aggregate cancellation estimate; never subtract it twice from net demand."),
    ]
    if row["acquisition_price_ceiling"] is not None:
        gates.insert(1,rule("quote_ceiling_exceeded", "unit_acquisition_cost", ">",
                             decimal(row["acquisition_price_ceiling"]), "currency_per_unit",
                             "hold_and_reoptimize", "Standalone expected-profit/ROI ceiling exceeded; not a portfolio-safe price."))
    check = checkpoint(o.observed_at, o.service_date, settings)
    if check is not None:
        target = (Decimal(q)*settings.minimum_sold_share_by_checkpoint).to_integral_value(rounding=ROUND_CEILING)
        gates.append(rule("sales_checkpoint_shortfall", "confirmed_sales_of_held_inventory", "<", target,
                          "units", "review_exit_options",
                          "If inventory was actually acquired, review discount/resale or contract-permitted release; no automatic exit.",
                          evaluate_from=check))
    return tuple(gates)


def position_from_source(row: dict, o: ObservedOpportunity, f: ForecastPoint,
                         config: AppConfig, screening: OpportunitySettings,
                         economics: BacktestSettings, settings: PlaybookSettings) -> PositionRecommendation:
    """Derive facts from the verified position and its as-of observation, not future labels."""
    score = score_opportunity(o,f,config,economics,screening)
    regimes = market_regimes(screening,config.optimize.scenarios)
    q = row["units"]
    demand = (score.addressable_p10,score.addressable_p50,score.addressable_p90)
    sale = (score.sale_p10,score.sale_p50,score.sale_p90)
    profits = tuple(decimal(row["regime_profits"][r.name]) for r in regimes)
    full_weight = mean(tuple(Decimal(demand[r.demand_index]>=q) for r in regimes),regimes)
    loss_weight = mean(tuple(Decimal(p<ZERO) for p in profits),regimes)
    weighted_quote = mean(tuple(sale[r.price_index] for r in regimes),regimes)
    deadline = review_window(o.observed_at,o.service_date,settings)
    drivers = [
        f"Addressable demand low/central/high = {demand[0]}/{demand[1]}/{demand[2]} units; "
        f"portfolio selected {q} within observed capacity {o.remaining_capacity}.",
        f"Central modeled sale quote {sale[1]:.2f} {o.currency}; financed unit cost "
        f"{score.financed_unit_cost:.2f} {o.currency} (contribution also subtracts forgone commission).",
        f"Forecast cancellation share {f.cancellation_share:.2%}; "
        f"{o.known_event_count} known events; {o.current_searches} searches and {o.current_bookings} bookings at checkpoint.",
        (f"Prior-year booking pace ratio {o.pace_vs_prior_year_ratio:.2f}x."
         if o.pace_vs_prior_year_ratio is not None else "Prior-year booking pace unavailable."),
    ]
    if deadline is None:
        drivers.append("No review window remains; do not consider a purchase without a fresh plan.")
    if checkpoint(o.observed_at,o.service_date,settings) is None:
        drivers.append("No full pre-service-day sales checkpoint; require manual short-lead review.")
    return PositionRecommendation(
        row_id=o.row_id,product_id=o.product_id,product_type=o.product_type,city=o.city,
        supplier=o.supplier,route=o.route,rate_plan=o.rate_plan,departure_hour=o.departure_hour,
        service_date=o.service_date,observed_at=o.observed_at,proposed_units=q,
        minimum_lot=row["min_lot"],remaining_capacity=o.remaining_capacity,
        unit_acquisition_cost=row["unit_cost"],financed_unit_cost=row["financed_unit_cost"],
        committed_capital=row["capital"],salvage_per_unit=row["salvage_per_unit"],
        acquisition_price_ceiling=row["acquisition_price_ceiling"],buy_by=deadline,
        timing_status="review_window_available" if deadline is not None else "no_review_window",
        expected_sale_quote=weighted_quote,expected_incremental_profit=row["expected_incremental_profit"],
        expected_sell_through=row["expected_sell_through"],full_sell_through_scenario_weight=full_weight,
        modeled_loss_scenario_weight=loss_weight,worst_regime_profit=min(profits),
        expected_incremental_roi=decimal(row["expected_incremental_profit"])/decimal(row["capital"]),
        signals=Signals(demand_net=f.demand,addressable_units=demand,sale_quotes=sale,
                        cancellation_share=f.cancellation_share,prior_year_pace_ratio=o.pace_vs_prior_year_ratio,
                        known_event_count=o.known_event_count,current_searches=o.current_searches,
                        current_bookings=o.current_bookings,confirmed_inventory=o.confirmed,
                        inventory_capacity=o.capacity),
        reason_top_drivers=tuple(drivers),exit_triggers=position_triggers(o,row,screening,settings,deadline),
    )


def hotel_inquiries(pairs, config: AppConfig, economics: BacktestSettings,
                    screening: OpportunitySettings, settings: PlaybookSettings) -> tuple[HotelAlternative, ...]:
    """Hypothetical no-commitment requests, not sourced prices or contracts."""
    candidates = []
    for o,f in pairs:
        if (o.product_type != "hotel" or o.lead_days > config.data.horizon_days
                or f.cancellation_share > screening.max_predicted_cancellation_share
                or review_window(o.observed_at,o.service_date,settings) is None):
            continue
        units = min(o.remaining_capacity,floor_units(f.demand_p50*decimal(economics.addressable_share)))
        if units < settings.min_hotel_request_units:
            continue
        top_up = o.comparison_available and o.pace_vs_prior_year_ratio is not None and (
            o.pace_vs_prior_year_ratio > settings.top_up_pace_threshold)
        candidates.append(HotelAlternative(
            row_id=o.row_id,product_id=o.product_id,supplier=o.supplier,city=o.city,
            service_date=o.service_date,rate_plan=o.rate_plan or "",indicative_request_units=units,
            modes_to_inquire_about=("allotment","top_up") if top_up else ("allotment",),
            prior_year_pace_ratio=o.pace_vs_prior_year_ratio,cancellation_share=f.cancellation_share,
            reason=("Central addressable demand and capacity support a non-binding inquiry; "
                    + ("pace also exceeds the configured top-up threshold." if top_up
                       else "no top-up signal established.")),
        ))
    return tuple(sorted(candidates,key=lambda x:(-x.indicative_request_units,x.row_id))[
        :settings.max_hotel_alternatives])


def select_plan(plans: list[dict], budget: Decimal | None) -> dict:
    if budget is None:
        matches = [p for p in plans if decimal(p["multiplier"]) == 1]
    else:
        matches = [p for p in plans if decimal(p["budget"]) == budget]
    if len(matches) != 1:
        raise ValueError("exact requested budget not recorded in the verified plan; run optimizer first")
    return matches[0]


def build_document(plan_dir: Path, settings: PlaybookSettings, *,
                   budget: Decimal | None = None, generated_at: datetime | None = None) -> PlaybookDocument:
    """Only verified Phase 6 artifacts enter this phase; no solver/label/estimator execution."""
    checked = verify_plan(plan_dir)
    manifest = json.loads((plan_dir/"plan_manifest.json").read_text(encoding="utf-8"))
    if checked["plan_id"] != manifest["plan_id"] or checked["status"] != "verified":
        raise ValueError("plan source verification mismatch")
    plan = select_plan(json.loads((plan_dir/"plans.json").read_text(encoding="utf-8")),budget)
    config = with_budget(AppConfig.model_validate(manifest["config"]),decimal(plan["budget"]))
    screen = OpportunitySettings.model_validate(manifest["screening"])
    econ = BacktestSettings.model_validate(manifest["economics"])
    optimize = OptimizerSettings.model_validate(manifest["optimizer_settings"])
    pairs = validate_snapshot([
        (ObservedOpportunity.model_validate(r["observation"]),ForecastPoint.model_validate(r["forecast"]))
        for r in json.loads((plan_dir/"snapshot.json").read_text(encoding="utf-8"))
    ],config.budget.currency)
    by_id = {o.row_id:(o,f) for o,f in pairs}
    positions = tuple(position_from_source(row,*by_id[row["row_id"]],config,screen,econ,settings)
                      for row in plan["positions"])
    p,g = plan["portfolio"],plan["greedy"]
    stop = p["stop_loss"]
    target = decimal(stop["target"])
    cutoff = datetime.fromisoformat(manifest["observed_at"])
    caps = group_limits(config,optimize)
    return PlaybookDocument(
        status="draft_review_only" if positions else "no_prebuy_selected",
        decision_scope=manifest["decision_scope"],
        generated_at=generated_at or datetime.now(timezone.utc),observed_at=cutoff,
        budget=config.budget.amount,currency=config.budget.currency,risk_profile=plan["risk_profile"],
        solver_status=plan["solver_status"],solver_gap=plan["solver_gap"],
        capital_used=p["capital_used"],unspent_capital=p["unspent_capital"],
        capital_by_type=p["capital_by_type"],expected_incremental_profit=p["expected_incremental_profit"],
        objective=p["objective"],regime_profits=p["regime_profits"],exposures=p["exposures"],
        exposure_limits=caps,max_active_positions=config.optimize.max_active_positions,
        risk=RiskSummary(
            cvar_alpha=decimal(config.optimize.alpha),modeled_cvar_loss=p["modeled_cvar_loss"],
            stop_loss_target=target,modeled_headroom=stop["headroom"],worst_regime_profit=p["worst_regime_profit"],
            worst_modeled_loss=max(ZERO,-decimal(p["worst_regime_profit"])),
            risk_aversion=decimal(config.risk.risk_aversion),unique_regimes=len(manifest["regimes"]),
            weighted_scenarios=manifest["scenario_count"],
            portfolio_triggers=(
                rule("portfolio_cvar_breach","recomputed_portfolio_cvar_loss",">",target,"currency",
                     "freeze_and_escalate","If a refreshed joint risk estimate exceeds the modeled cap, freeze new proposals and escalate."),
                rule("realized_loss_limit","cumulative_realized_incremental_loss",">=",target,"currency",
                     "freeze_and_escalate","Future live control: freeze new commitments and review exits. Not monitored or enforced here."),
            ),
        ),
        positions=positions,
        alternative_portfolios=(
            Comparator(kind="constrained_roi_greedy",positions=g["positions"],units=g["units"],
                       capital_used=g["capital_used"],expected_incremental_profit=g["expected_incremental_profit"],
                       modeled_cvar_loss=g["modeled_cvar_loss"],worst_regime_profit=g["worst_regime_profit"],
                       note="Same snapshot and shared limits; alternative, not an additive allocation."),
            Comparator(kind="no_pre_buy",positions=0,units=0,capital_used=ZERO,expected_incremental_profit=ZERO,
                       modeled_cvar_loss=ZERO,worst_regime_profit=ZERO,note="Zero incremental contribution by baseline definition, not zero ordinary commission revenue."),
        ),
        hotel_alternatives=hotel_inquiries(pairs,config,econ,screen,settings),
        approval_checklist=(
            "Confirm actual supplier quote, currency, availability, lot, taxes, cancellation, payment and release terms.",
            "Confirm current forecast, demand access, capital and all exposure limits; re-optimize after any change.",
            "Review all modeled losses and operational risk; no zero-loss or maximum-loss guarantee.",
            "Obtain authorized human approval in a real governed system; this historical synthetic draft cannot authorize purchases.",
            "Set up monitored sales checkpoints and contract-permitted exit options before commitment.",
        ),
        assumptions=tuple(manifest["limitations"])+(
            f"Net addressable demand share {econ.addressable_share:.0%}; sale quote multiplier {econ.sale_quote_multiplier:.0%}; "
            f"pre-buy discount {econ.prebuy_discount:.0%}; forgone commission {econ.commission_rate:.0%}; "
            f"annual finance rate {config.optimize.annual_cost_of_capital:.0%}. All illustrative.",
            f"Quote review within {settings.quote_review_hours}h of cutoff with {settings.service_buffer_hours}h "
            "service-date buffer; not a supplier guarantee. Buy-by times are historical and UTC.",
            f"Sales review target {settings.minimum_sold_share_by_checkpoint:.0%} of proposed units, "
            f"normally {settings.sales_checkpoint_days_before_service} days before service; heuristic, not calibrated.",
            "Forecast drivers explain observed facts and modeled economics, not causal feature attribution.",
            "Hotel allotment/top-up inquiries are unpriced, unconfirmed alternatives; never add them to the portfolio.",
            "Full sell-through and loss scenario weights are illustrative regime mass, not calibrated probabilities.",
            "No live inventory, continuous risk monitoring, execution, exit or human approval workflow is implemented.",
        ),
        data_sources=(
            "Phase 1 synthetic digital twin; no TBO internal data.",
            "Phase 3 point-in-time features and Phase 4 held-out forecasts via Phase 5 verified ranking.",
            "Phase 6 frozen plan manifest, plans.json and snapshot.json; no post-cutoff labels used.",
        ),
        lineage=Lineage(plan_id=manifest["plan_id"],ranking_id=manifest["ranking_id"],
                        forecast_id=manifest["forecast_id"],feature_set_id=manifest["feature_set_id"],
                        dataset_id=manifest["dataset_id"],config_hash=plan["config_hash"],
                        review_policy_hash=settings.fingerprint),
    )
