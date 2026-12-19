"""Daily historical replay: current information, fixed holdings, maturity-only outcomes."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from procure_iq.core.config import AppConfig
from procure_iq.features.contracts import LabelRow
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity, validate_pair
from procure_iq.opportunity.scoring import floor_units, scenario_profit
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.optimize.constraints import Choice, group_keys, group_limits
from procure_iq.optimize.rolling import Reserve, allocate, audit_new, greedy, key_for
from procure_iq.optimize.scenarios import cvar_loss, market_regimes, mean
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.pipelines.plan import build_options
from procure_iq.risk.stop_loss import freeze_reasons
from procure_iq.simulate.contracts import ZERO, cents, decimal
from procure_iq.simulate.replay_settings import ReplaySettings
from procure_iq.simulate.settings import BacktestSettings

Pair = tuple[ObservedOpportunity, ForecastPoint]


def utc(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), timezone.utc)


class MaturityFeed:
    """Labels are isolated from allocator inputs and released only on their maturity day."""
    def __init__(self, labels: dict[str, LabelRow]):
        self.__labels = labels

    def settle(self, row_id: str, day: date) -> LabelRow:
        label = self.__labels[row_id]
        if label.label_available_at != utc(day) or label.service_date != day:
            raise ValueError("outcome not available at this replay cutoff")
        return label


def stressed_forecast(fc: ForecastPoint, day: date, settings: ReplaySettings) -> ForecastPoint:
    demand, price = settings.factors(day)
    # Stress never modifies historic observed quotes or acquisition cost.
    update = {f"demand_p{p}": v*demand for p, v in zip((10, 50, 90), fc.demand, strict=True)}
    update.update({f"price_p{p}": v*price for p, v in zip((10, 50, 90), fc.prices, strict=True)})
    # Scenario prices can round to zero; the forecast contract itself remains positive.
    return ForecastPoint.model_validate(fc.model_dump() | update)


@dataclass
class Held:
    choice: Choice
    latest: Pair
    reviews: set[str]

    @property
    def observation(self):
        return self.choice.candidate.observation


def mark(held: Held, day: date, economics: BacktestSettings, replay: ReplaySettings, regimes):
    """Purchase-relative demand proxy; latest future quote represents all modeled sales."""
    o, f = held.latest
    original, s = held.observation, held.choice.candidate.score
    if (o.observed_at > utc(day) or o.observed_at < original.observed_at
            or (o.product_id, o.service_date) != key_for(held.choice)):
        raise ValueError("invalid held mark cutoff or identity")
    demand_factor, price_factor = replay.factors(day)
    share, multiplier = decimal(economics.addressable_share), decimal(economics.sale_quote_multiplier)
    demand = tuple(floor_units(max(ZERO, decimal(o.confirmed-original.confirmed)+q)*share*demand_factor)
                   for q in f.demand)
    price = tuple(cents(p*multiplier*price_factor) for p in f.prices)
    results = [scenario_profit(held.choice.units, demand[r.demand_index], price[r.price_index],
                               s.financed_unit_cost, s.salvage_per_unit,
                               decimal(economics.commission_rate), decimal(r.count)) for r in regimes]
    return tuple(r.incremental_profit for r in results), min(demand[1], held.choice.units)


def settle_held(held: Held, label: LabelRow, day: date, economics: BacktestSettings,
                replay: ReplaySettings) -> dict:
    o, c, s = held.observation, held.choice, held.choice.candidate.score
    if (label.row_id != o.row_id or label.observed_at != o.observed_at or
            label.service_date != day or label.label_available_at != utc(day)):
        raise ValueError("settlement label identity or cutoff mismatch")
    df, pf = replay.factors(day)
    demand = floor_units(decimal(label.remaining_net_confirmed)*decimal(economics.addressable_share)*df)
    quote = (decimal(label.future_weighted_market_quote) if label.future_weighted_market_quote is not None
             else o.market_quote)
    price = cents(quote*decimal(economics.sale_quote_multiplier)*pf)
    result = scenario_profit(c.units, demand, price, s.financed_unit_cost, s.salvage_per_unit,
                             decimal(economics.commission_rate), Decimal(1))
    sold = result.sold_units
    return {"row_id": o.row_id, "product_id": o.product_id, "product_type": o.product_type,
            "city": o.city, "supplier": o.supplier, "route": o.route or "",
            "acquired_on": str(o.observed_at.date()), "service_date": str(day), "units": c.units,
            "sold_units": sold, "unsold_units": c.units-sold, "capital": str(c.capital),
            "unit_cost": str(s.unit_cost), "financed_unit_cost": str(s.financed_unit_cost),
            "sale_price": str(price), "sale_revenue": str(price*sold),
            "salvage_revenue": str(s.salvage_per_unit*(c.units-sold)),
            "financing_cost": str((s.financed_unit_cost-s.unit_cost)*c.units),
            "foregone_commission": str(cents(price*decimal(economics.commission_rate))*sold),
            "cash_profit": str(result.cash_profit), "incremental_profit": str(result.incremental_profit),
            "forecast_incremental_profit_at_purchase": str(c.expected_profit),
            "stress_applied": df != 1 or pf != 1}


@dataclass(frozen=True)
class ReplayResult:
    daily: list[dict]
    trades: list[dict]
    events: list[dict]
    summary: dict


def run_replay(snapshots: dict[date, list[Pair]], maturity: MaturityFeed, config: AppConfig,
               screening: OpportunitySettings, economics: BacktestSettings, opt: OptimizerSettings,
               settings: ReplaySettings, *, policy: str = "milp",
               decisions: dict[str, dict] | None = None,
               decision_end: date | None = None,
               progress: Callable[[str], None] = lambda _: None) -> ReplayResult:
    if not snapshots or policy not in ("milp", "greedy", "no_prebuy"):
        raise ValueError("invalid replay inputs or policy")
    if config.optimize.method != "cvar_milp":
        raise ValueError("unsupported rolling optimizer")
    for day, pairs in snapshots.items():
        if not pairs or any(o.observed_at != utc(day) for o, _ in pairs):
            raise ValueError("non-UTC-midnight or empty replay snapshot")
        if len({(o.product_id, o.service_date) for o, _ in pairs}) != len(pairs):
            raise ValueError("duplicate replay opportunity")
        for o, f in pairs:
            validate_pair(o, f)
            if o.currency != config.budget.currency:
                raise ValueError("replay currency mismatch")
    start = min(snapshots)
    last = max(day for day in snapshots if decision_end is None or day <= decision_end)
    end = max(o.service_date for day, pairs in snapshots.items() if day <= last for o, _ in pairs)
    if settings.stress_start and not start <= settings.stress_start <= end:
        raise ValueError("stress date outside replay window")
    regimes = market_regimes(screening, config.optimize.scenarios)
    alpha = decimal(config.optimize.alpha)
    book: dict[tuple, Held] = {}
    purchased = set()
    cash = config.budget.amount
    realized = cash_profit = peak = ZERO
    frozen = False
    freeze_day = None
    daily, trades, events = [], [], []
    reasons_count = Counter()
    limits = group_limits(config, opt)

    def event(day, kind, **fields):
        events.append({"sequence": len(events)+1, "day": str(day), "type": kind, **fields})

    def reserve(day):
        committed = sum((h.choice.capital for h in book.values()), ZERO)
        exposure = defaultdict(Decimal)
        profits = [realized for _ in regimes]
        for h in book.values():
            for key in group_keys(h.choice.candidate):
                exposure[key] += h.choice.capital
            values, _ = mark(h, day, economics, settings, regimes)
            for i, val in enumerate(values):
                profits[i] += val
        if (committed > config.budget.amount or cash < ZERO or
                len(book) > config.optimize.max_active_positions or
                any(val > limits[k[0]] for k, val in exposure.items()) or
                cash+committed != config.budget.amount+cash_profit):
            raise ValueError("rolling balance or concentration invariant violated")
        return Reserve(committed, cash, len(book), dict(exposure), tuple(profits), frozenset(purchased))

    day = start
    while day <= end:
        if day == settings.stress_start:
            event(day, "stress_started", demand_multiplier=str(settings.stress_demand_multiplier),
                  price_multiplier=str(settings.stress_price_multiplier))
        pnl_today = cash_pnl_today = ZERO
        matured = 0
        # Realized only at the original label's service-date UTC boundary.
        for key in sorted(book):
            h = book[key]
            if h.observation.service_date != day:
                continue
            trade = settle_held(h, maturity.settle(h.observation.row_id, day), day, economics, settings)
            trades.append(trade)
            cash += decimal(trade["sale_revenue"])+decimal(trade["salvage_revenue"])
            pnl_today += decimal(trade["incremental_profit"])
            cash_pnl_today += decimal(trade["cash_profit"])
            del book[key]
            matured += 1
            event(day, "settlement", row_id=trade["row_id"], sold_units=trade["sold_units"],
                  unsold_units=trade["unsold_units"], incremental_profit=trade["incremental_profit"])
        realized += pnl_today
        cash_profit += cash_pnl_today
        peak = max(peak, realized)
        current = snapshots.get(day, [])
        by_key = {(o.product_id, o.service_date): (o, f) for o, f in current}
        fresh = 0
        for key, h in sorted(book.items()):
            if key in by_key:
                h.latest = by_key[key]
                fresh += 1
            o, fc = h.latest
            _, median = mark(h, day, economics, settings, regimes)
            proxy = floor_units(max(ZERO, decimal(o.confirmed-h.observation.confirmed)) *
                                decimal(economics.addressable_share)*settings.factors(day)[0])
            checks = []
            if fc.cancellation_share > screening.max_predicted_cancellation_share:
                checks.append("cancellation_review")
            if decimal(median)/h.choice.units < screening.min_median_sell_through:
                checks.append("median_sell_through_review")
            # An observation of net market bookings is not an actual sale from our inventory.
            if day >= h.observation.service_date-timedelta(days=settings.checkpoint_days_before_service):
                if decimal(min(proxy, h.choice.units))/h.choice.units < settings.minimum_proxy_sell_through:
                    checks.append("proxy_checkpoint_shortfall")
            for code in checks:
                if code not in h.reviews:
                    h.reviews.add(code)
                    reasons_count[code] += 1
                    event(day, "position_review", row_id=h.observation.row_id, reason=code,
                          observation_date=str(o.observed_at.date()), age_days=(day-o.observed_at.date()).days,
                          action="review_only_no_early_liquidation")
        state = reserve(day)
        pre_cvar = cvar_loss(state.profits, regimes, alpha)
        breach = freeze_reasons(realized, pre_cvar, config.stop_loss_amount)
        if breach and not frozen:
            frozen, freeze_day = True, day
            event(day, "stop_loss_freeze", reasons=list(breach), committed_capital=str(state.capital),
                  realized_incremental_profit=str(realized), projected_cvar=str(pre_cvar),
                  stop_loss_target=str(config.stop_loss_amount), action="block_new_commitments_until_run_end")
        chosen = []
        option_count = 0
        eligible = current if day <= last else []
        available_pairs = [(o, stressed_forecast(f, day, settings)) for o, f in eligible
                           if (o.product_id, o.service_date) not in purchased]
        solver_status = ("frozen" if frozen else "no_prebuy" if policy == "no_prebuy" else
                         "monitor_only" if day > last else "no_snapshot" if not current else "position_cap" if
                         state.positions >= config.optimize.max_active_positions else
                         "no_cash" if cash <= ZERO else "no_options")
        if (not frozen and policy != "no_prebuy" and eligible and
                state.positions < config.optimize.max_active_positions and cash > ZERO):
            options, _ = build_options(available_pairs, config, screening, economics, regimes)
            option_count = len(options)
            if decisions is not None:
                receipt = decisions[str(day)]
                lookup = {(c.candidate.observation.row_id, c.units): c for c in options}
                chosen = [lookup[(r["row_id"], r["units"])] for r in receipt["buys"]]
                solver_status = receipt["solver_status"]
                allowed = ("milp_gap_target_met", "milp_limit_feasible", "greedy_fallback_solver",
                           "greedy_fallback_noninteger", "greedy_fallback_audit",
                           "greedy_fallback_objective", "no_options") if policy == "milp" else ("greedy", "no_options")
                if solver_status not in allowed or (solver_status == "no_options") != (not options):
                    raise ValueError("invalid recorded solver state")
                expected, comparator = greedy(options, state, config, opt, regimes)
                if policy == "greedy" or solver_status.startswith("greedy_fallback"):
                    if {(c.candidate.observation.row_id, c.units) for c in chosen} != {
                            (c.candidate.observation.row_id, c.units) for c in expected}:
                        raise ValueError("greedy decisions do not reconcile")
                if audit_new(chosen, state, config, opt, regimes) < comparator:
                    raise ValueError("recorded allocation worse than feasible greedy")
            elif policy == "milp":
                chosen, solver_status = allocate(options, state, config, opt, regimes)
            else:
                chosen, _ = greedy(options, state, config, opt, regimes)
                solver_status = "greedy" if options else "no_options"
            audit_new(chosen, state, config, opt, regimes)
        if frozen and chosen:
            raise ValueError("new commitment after risk freeze")
        receipts = []
        for c in sorted(chosen, key=lambda c: c.candidate.observation.row_id):
            o = c.candidate.observation
            k = key_for(c)
            h = Held(c, by_key[k], set())
            book[k] = h
            purchased.add(k)
            cash -= c.capital
            receipt = {"row_id": o.row_id, "units": c.units}
            receipts.append(receipt)
            event(day, "virtual_purchase", **receipt, capital=str(c.capital), service_date=str(o.service_date),
                  expected_incremental_profit=str(c.expected_profit), product_type=o.product_type,
                  execution_authorized=False)
        after = reserve(day)
        risk = cvar_loss(after.profits, regimes, alpha)
        if chosen and risk > config.stop_loss_amount:
            raise ValueError("post-allocation risk exceeds cap")
        if decisions is not None and decisions.get(str(day)) != {"buys": receipts, "solver_status": solver_status}:
            raise ValueError("replay decision record mismatch")
        daily.append({"day": str(day), "candidates": len(current), "options": option_count,
                      "buys": len(receipts), "units_bought": sum(r["units"] for r in receipts),
                      "matured": matured, "active_positions": after.positions, "fresh_held_marks": fresh,
                      "max_mark_age_days": max(((day-h.latest[0].observed_at.date()).days for h in book.values()), default=0),
                      "capital_committed": str(after.capital), "cash_available": str(cash),
                      "book_equity_at_cost": str(cash+after.capital),
                      "realized_incremental_profit": str(pnl_today), "cumulative_incremental_profit": str(realized),
                      "cumulative_cash_profit": str(cash_profit), "realized_drawdown": str(peak-realized),
                      "projected_mean_total_profit": str(mean(after.profits, regimes)),
                      "pre_commit_cvar": str(pre_cvar), "post_commit_cvar": str(risk),
                      "stop_loss_target": str(config.stop_loss_amount), "frozen": frozen,
                      "solver_status": solver_status,
                      "max_city_exposure": str(max((v for k,v in after.exposures.items() if k[0]=="city"), default=ZERO)),
                      "max_supplier_exposure": str(max((v for k,v in after.exposures.items() if k[0]=="supplier"), default=ZERO)),
                      "max_route_exposure": str(max((v for k,v in after.exposures.items() if k[0]=="route"), default=ZERO))})
        if current and (chosen or day == start or day == freeze_day):
            progress(f"{day}: bought {len(chosen)}, held {after.positions}, CVaR {risk}, frozen={frozen}")
        day += timedelta(days=1)
    if book or cash != config.budget.amount+cash_profit or len(trades) != len(purchased):
        raise ValueError("unsettled inventory or terminal ledger mismatch")
    if decisions is not None and set(decisions) != {r["day"] for r in daily}:
        raise ValueError("decision journal dates mismatch")
    if sum((decimal(t["incremental_profit"]) for t in trades), ZERO) != realized:
        raise ValueError("realized contribution mismatch")
    units = sum(t["units"] for t in trades)
    sold = sum(t["sold_units"] for t in trades)
    summary = {"policy": policy, "currency": config.budget.currency, "budget": str(config.budget.amount),
               "start": str(start), "last_decision_cutoff": str(last), "end": str(end), "days": len(daily),
               "purchases": len(trades), "units_purchased": units, "units_sold": sold,
               "units_unsold": units-sold, "sell_through": str(decimal(sold)/units) if units else None,
               "incremental_profit": str(realized), "cash_profit": str(cash_profit),
               "ending_cash": str(cash), "peak_committed_capital": str(max(decimal(r["capital_committed"]) for r in daily)),
               "max_drawdown": str(max(decimal(r["realized_drawdown"]) for r in daily)),
               "max_projected_cvar": str(max(decimal(r["post_commit_cvar"]) for r in daily)),
               "stop_loss_target": str(config.stop_loss_amount), "freeze_day": str(freeze_day) if freeze_day else None,
               "frozen_days": sum(r["frozen"] for r in daily), "position_reviews": dict(sorted(reasons_count.items())),
               "solver_status_counts": dict(sorted(Counter(r["solver_status"] for r in daily).items())),
               "no_prebuy_incremental_reference": "0", "terminal_open_positions": 0,
               "simulated_stop_loss_enforced": True, "execution_authorized": False}
    return ReplayResult(daily, trades, events, summary)
