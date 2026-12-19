"""Rolling allocation with fixed already-held exposures and scenario offsets.

The daily optimizer does not liquidate or resize committed positions. New sizes use
Phase 6 options; exact Decimal constraints are audited after HiGHS returns.
"""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from procure_iq.core.config import AppConfig
from procure_iq.optimize.constraints import Choice, group_keys, group_limits
from procure_iq.optimize.scenarios import Regime, cvar_loss, mean
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.simulate.contracts import ZERO, decimal


@dataclass(frozen=True)
class Reserve:
    capital: Decimal
    cash: Decimal
    positions: int
    exposures: dict[tuple[str, str], Decimal]
    profits: tuple[Decimal, ...]  # realized incremental + held mark, one value per regime
    blocked_keys: frozenset[tuple]  # purchased product/service-date keys


def key_for(choice: Choice) -> tuple:
    o = choice.candidate.observation
    return o.product_id, o.service_date


def audit_new(choices: list[Choice], state: Reserve, config: AppConfig,
              settings: OptimizerSettings, regimes: tuple[Regime, ...]) -> Decimal:
    keys = {key_for(c) for c in choices}
    if (len(keys) != len(choices) or keys & state.blocked_keys or
            state.positions + len(choices) > config.optimize.max_active_positions):
        raise ValueError("duplicate or excessive rolling positions")
    if len({c.candidate.observation.observed_at for c in choices}) > 1:
        raise ValueError("mixed decision cutoffs")
    added = sum((c.capital for c in choices), ZERO)
    if added > state.cash or state.capital + added > config.budget.amount:
        raise ValueError("rolling cash or capital cap exceeded")
    exposures = defaultdict(Decimal, state.exposures)
    for c in choices:
        s, o = c.candidate.score, c.candidate.observation
        if (s.reasons or not s.min_lot <= c.units <= min(s.max_units, o.remaining_capacity)
                or c.capital != s.financed_unit_cost*c.units or c.capital <= ZERO
                or o.currency != config.budget.currency):
            raise ValueError("invalid rolling choice")
        for key in group_keys(c.candidate):
            exposures[key] += c.capital
    limits = group_limits(config, settings)
    if any(v > limits[k[0]] for k, v in exposures.items()):
        raise ValueError("rolling concentration cap exceeded")
    profits = tuple(p + sum((c.profits[i] for c in choices), ZERO)
                    for i, p in enumerate(state.profits))
    risk = cvar_loss(profits, regimes, decimal(config.optimize.alpha))
    if risk > config.stop_loss_amount:
        raise ValueError("rolling CVaR cap exceeded")
    return mean(profits, regimes) - decimal(config.risk.risk_aversion)*risk


def greedy(options, state, config, settings, regimes):
    chosen = []
    objective = audit_new(chosen, state, config, settings, regimes)
    alpha = decimal(config.optimize.alpha)
    aversion = decimal(config.risk.risk_aversion)
    options = sorted(options, key=lambda c: (
        -(c.expected_profit-aversion*cvar_loss(c.profits, regimes, alpha))/c.capital,
        c.candidate.observation.row_id, c.units))
    used = set(state.blocked_keys)
    for c in options:
        if state.positions + len(chosen) >= config.optimize.max_active_positions:
            break
        if key_for(c) in used:
            continue
        try:
            after = audit_new(chosen+[c], state, config, settings, regimes)
        except ValueError:
            continue
        if after > objective:
            chosen.append(c)
            used.add(key_for(c))
            objective = after
    return chosen, objective


def allocate(options: list[Choice], state: Reserve, config: AppConfig,
             settings: OptimizerSettings, regimes: tuple[Regime, ...]) -> tuple[list[Choice], str]:
    """Solve for additions only; exact-audited feasible greedy fallback."""
    baseline, objective = greedy(options, state, config, settings, regimes)
    if not options:
        return [], "no_options"
    n, m = len(options), len(regimes)
    scale = float(config.budget.amount)
    weights = np.array([r.count for r in regimes], dtype=float)
    weights /= weights.sum()
    tail = weights/(1-config.optimize.alpha)
    eta, z = n, n+1
    cost = np.r_[[-float(c.expected_profit)/scale for c in options],
                 config.risk.risk_aversion, config.risk.risk_aversion*tail]
    rows, cols, values, lower, upper = [], [], [], [], []

    def constraint(items, ub):
        row = len(upper)
        for col, val in items:
            if val:
                rows.append(row)
                cols.append(col)
                values.append(float(val))
        lower.append(-np.inf)
        upper.append(float(ub))

    capital = [float(c.capital)/scale for c in options]
    constraint(enumerate(capital), min(state.cash, config.budget.amount-state.capital)/decimal(scale))
    constraint(((i, 1) for i in range(n)), config.optimize.max_active_positions-state.positions)
    by_key, by_group = defaultdict(list), defaultdict(list)
    for i, c in enumerate(options):
        by_key[key_for(c)].append(i)
        for k in group_keys(c.candidate):
            by_group[k].append(i)
    for key, indexes in by_key.items():
        constraint(((i, 1) for i in indexes), int(key not in state.blocked_keys))
    limits = group_limits(config, settings)
    for key, indexes in by_group.items():
        constraint(((i, capital[i]) for i in indexes),
                   (limits[key[0]]-state.exposures.get(key, ZERO))/decimal(scale))
    for j in range(m):
        constraint([(i, -float(c.profits[j])/scale) for i, c in enumerate(options)] +
                   [(eta, -1), (z+j, -1)], float(state.profits[j])/scale)
    constraint([(eta, 1), *((z+j, w) for j, w in enumerate(tail))],
               float(config.stop_loss_amount)/scale)
    matrix = coo_matrix((values, (rows, cols)), shape=(len(upper), n+1+m)).tocsc()
    result = milp(cost, integrality=np.r_[np.ones(n), np.zeros(1+m)],
                  bounds=Bounds(np.zeros(n+1+m), np.r_[np.ones(n), np.full(1+m, np.inf)]),
                  constraints=LinearConstraint(matrix, lower, upper),
                  options={"time_limit": settings.solver_time_limit_seconds,
                           "mip_rel_gap": settings.mip_relative_gap})
    if result.status not in (0, 1) or result.x is None:
        return baseline, "greedy_fallback_solver"
    x = result.x[:n]
    if not np.all(np.isfinite(x)) or np.max(np.abs(x-np.rint(x))) > 1e-5:
        return baseline, "greedy_fallback_noninteger"
    selected = [c for c, v in zip(options, x, strict=True) if v > .5]
    try:
        actual = audit_new(selected, state, config, settings, regimes)
    except ValueError:
        return baseline, "greedy_fallback_audit"
    if actual < objective:
        return baseline, "greedy_fallback_objective"
    return selected, "milp_gap_target_met" if result.status == 0 else "milp_limit_feasible"
