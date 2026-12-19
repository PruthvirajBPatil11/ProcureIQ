"""Walk-forward portfolio replay with a shared, revolving capital constraint."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_FLOOR
from collections.abc import Sequence

from procure_iq.core.config import AppConfig
from procure_iq.simulate.contracts import (
    DailyResult, DecisionCandidate, OpportunityKey, Position, Recommendation, Settlement,
    ZERO, cents, decimal,
)
from procure_iq.simulate.market import MarketDataset
from procure_iq.simulate.policies import baseline_policies, oracle_recommendations
from procure_iq.simulate.settings import BacktestSettings, PolicyName
from procure_iq.simulate.settlement import commission, settle


@dataclass(frozen=True, slots=True)
class PolicyRun:
    name: PolicyName
    daily: tuple[DailyResult, ...]
    trades: tuple[Settlement, ...]
    rejected: dict[str, int]


class Portfolio:
    """Reserve effective acquisition cost across overlapping purchase windows."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.positions: dict[OpportunityKey, Position] = {}
        self.committed = ZERO
        self.city_committed: dict[str, Decimal] = defaultdict(lambda: ZERO)
        self.rejected: Counter = Counter()

    def buy(
        self, candidates: Sequence[DecisionCandidate], recommendations: Sequence[Recommendation],
        day: date,
    ) -> None:
        lookup = {c.key: c for c in candidates}
        seen = set()
        city_limit = self.config.budget.amount * decimal(self.config.optimize.max_city_share)
        for rec in recommendations:
            if rec.key in seen or rec.key not in lookup or rec.key in self.positions:
                raise ValueError("invalid or duplicate recommendation")
            seen.add(rec.key)
            c = lookup[rec.key]
            if c.decision_at.date() != day or c.key.service_date <= day:
                raise ValueError("position outside allowed decision window")
            if c.history_available_at >= c.decision_at:
                raise ValueError("future history in decision")
            if c.currency != self.config.budget.currency or c.financed_unit_cost <= ZERO:
                raise ValueError("invalid commitment currency or cost")
            if rec.desired_units < c.min_lot or rec.desired_units > c.max_units:
                raise ValueError("recommendation violates lot or available capacity")
            if len(self.positions) >= self.config.optimize.max_active_positions:
                self.rejected["active_position_cap"] += 1
                continue
            budget_room = self.config.budget.amount - self.committed
            city_room = city_limit - self.city_committed[c.city]
            budget_units = int((budget_room / c.financed_unit_cost).to_integral_value(
                rounding=ROUND_FLOOR))
            city_units = int((city_room / c.financed_unit_cost).to_integral_value(
                rounding=ROUND_FLOOR))
            qty = min(rec.desired_units, budget_units, city_units, c.max_units)
            if qty < c.min_lot:
                self.rejected["budget_or_city_cap"] += 1
                continue
            if qty < rec.desired_units:
                self.rejected["quantity_clipped"] += 1
            position = Position(c, qty, rec.reason)
            self.positions[c.key] = position
            self.committed += position.committed_capital
            self.city_committed[c.city] += position.committed_capital
            self.validate()

    def release(self, key: OpportunityKey) -> Position | None:
        position = self.positions.pop(key, None)
        if position is not None:
            self.committed -= position.committed_capital
            self.city_committed[position.candidate.city] -= position.committed_capital
            self.validate()
        return position

    def validate(self) -> None:
        if self.committed < ZERO or self.committed > self.config.budget.amount:
            raise ValueError("capital constraint violated")
        if len(self.positions) > self.config.optimize.max_active_positions:
            raise ValueError("active position limit violated")
        city_limit = self.config.budget.amount * decimal(self.config.optimize.max_city_share)
        if any(not ZERO <= capital <= city_limit for capital in self.city_committed.values()):
            raise ValueError("city limit violated")
        if sum(self.city_committed.values(), ZERO) != self.committed:
            raise ValueError("city commitments do not reconcile")
        if sum((p.committed_capital for p in self.positions.values()), ZERO) != self.committed:
            raise ValueError("positions do not reconcile")


def run_policy(
    market: MarketDataset, config: AppConfig, settings: BacktestSettings, name: PolicyName,
) -> PolicyRun:
    # Instantiate fresh per run, including the deterministic random policy.
    policy = baseline_policies(settings).get(name)
    if name != "oracle_reference" and policy is None:
        raise ValueError(f"unknown policy: {name}")
    portfolio = Portfolio(config)
    baseline_total = cumulative = peak = ZERO
    results, trades = [], []
    day = market.service_start - timedelta(days=settings.decision_lead_days)
    while day <= market.service_end:
        day_commission = incremental = ZERO
        # At service date, net demand and quote proxy are realized; release committed capital.
        # Settlement precedes new purchases at the same date (explicit convention).
        for outcome in market.settlement_by_day.get(day, ()):
            day_commission += commission(outcome, settings)
            position = portfolio.release(outcome.key)
            if position:
                settlement = settle(position, outcome, settings)
                trades.append(settlement)
                incremental += settlement.incremental_profit
        baseline_total += day_commission
        cumulative += incremental
        peak = max(peak, cumulative)
        candidates = market.candidates_by_day.get(day, ())
        # Only explicitly hindsight-labeled evaluation comparator sees outcomes.
        if name == "oracle_reference":
            recommendations = oracle_recommendations(candidates, market.outcomes, settings)
        else:
            recommendations = policy.recommend(candidates)
        portfolio.buy(candidates, recommendations, day)
        results.append(DailyResult(
            day=day, baseline_commission=cents(day_commission),
            realized_incremental_profit=cents(incremental),
            cumulative_incremental_profit=cents(cumulative),
            deployed_capital=cents(portfolio.committed),
            active_positions=len(portfolio.positions), equity_drawdown=cents(peak - cumulative),
        ))
        day += timedelta(days=1)
    if portfolio.positions or portfolio.committed != ZERO:
        raise ValueError("unsettled positions at end of history")
    if sum((r.incremental_profit for r in trades), ZERO) != cumulative:
        raise ValueError("settlement results do not reconcile")
    if sum((r.baseline_commission for r in results), ZERO) != baseline_total:
        raise ValueError("baseline commission does not reconcile")
    return PolicyRun(name, tuple(results), tuple(trades), dict(sorted(portfolio.rejected.items())))
