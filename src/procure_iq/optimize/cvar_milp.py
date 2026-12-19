"""Multiple-choice mixed-integer model using SciPy's bundled HiGHS solver."""
from collections import defaultdict
from dataclasses import dataclass
from math import isfinite

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from procure_iq.core.config import AppConfig
from procure_iq.optimize.constraints import Choice, Portfolio, audit, group_keys, group_limits
from procure_iq.optimize.greedy import greedy_allocate
from procure_iq.optimize.scenarios import Regime
from procure_iq.optimize.settings import OptimizerSettings


@dataclass(frozen=True, slots=True)
class Solution:
    choices: list[Choice]
    metrics: Portfolio
    greedy: Portfolio
    status: str
    solver_gap: float | None
    option_count: int


def solve(options: list[Choice], config: AppConfig, settings: OptimizerSettings,
          regimes: tuple[Regime, ...]) -> Solution:
    greedy = greedy_allocate(options, config, settings, regimes)
    baseline = audit(greedy, config, settings, regimes)
    if not options:
        return Solution([], baseline, baseline, "no_qualified_options", None, 0)
    n, m = len(options), len(regimes)
    eta = n
    z = n + 1
    # Scale all money by budget, keeping continuous solver coefficients near unity.
    scale = float(config.budget.amount)
    n_vars = n + 1 + m
    weights = np.array([r.count for r in regimes], dtype=float)
    weights /= weights.sum()
    tail_weights = weights / (1 - config.optimize.alpha)
    objective = np.zeros(n_vars)
    objective[:n] = [-float(c.expected_profit) / scale for c in options]
    objective[eta] = config.risk.risk_aversion
    objective[z:] = config.risk.risk_aversion * tail_weights
    rows: list[int] = []
    cols: list[int] = []
    values: list[float] = []
    lower: list[float] = []
    upper: list[float] = []

    def constraint(items, lb=-np.inf, ub=np.inf):
        row = len(lower)
        for col, value in items:
            if value:
                rows.append(row)
                cols.append(col)
                values.append(float(value))
        lower.append(lb)
        upper.append(ub)

    capital = [float(c.capital) / scale for c in options]
    constraint(enumerate(capital), ub=1)
    constraint(((i, 1) for i in range(n)), ub=config.optimize.max_active_positions)
    by_candidate: dict[str, list[int]] = defaultdict(list)
    by_group: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, choice in enumerate(options):
        by_candidate[choice.candidate.observation.row_id].append(i)
        for key in group_keys(choice.candidate):
            by_group[key].append(i)
    for indexes in by_candidate.values():
        constraint(((i, 1) for i in indexes), ub=1)
    limits = group_limits(config, settings)
    for key, indexes in by_group.items():
        constraint(((i, capital[i]) for i in indexes), ub=float(limits[key[0]]) / scale)
    for j in range(m):
        # z_s >= -profit_s - eta; eta,z nonnegative implement a loss floor of zero.
        constraint([(i, -float(c.profits[j]) / scale) for i, c in enumerate(options)]
                   + [(eta, -1), (z+j, -1)], ub=0)
    constraint([(eta, 1), *((z+j, w) for j, w in enumerate(tail_weights))],
               ub=float(config.stop_loss_amount) / scale)
    a = coo_matrix((values, (rows, cols)), shape=(len(lower), n_vars)).tocsc()
    result = milp(objective, integrality=np.r_[np.ones(n), np.zeros(1+m)],
                  bounds=Bounds(np.zeros(n_vars), np.r_[np.ones(n), np.full(1+m, np.inf)]),
                  constraints=LinearConstraint(a, lower, upper),
                  options={"time_limit": settings.solver_time_limit_seconds,
                           "mip_rel_gap": settings.mip_relative_gap})
    gap = getattr(result, "mip_gap", None)
    gap = float(gap) if gap is not None and isfinite(gap) else None
    if result.status not in (0, 1) or result.x is None:
        return Solution(greedy, baseline, baseline, f"greedy_fallback_status_{result.status}",
                        gap, n)
    x = result.x[:n]
    if not np.all(np.isfinite(x)) or np.max(np.abs(x-np.rint(x))) > 1e-5:
        return Solution(greedy, baseline, baseline, "greedy_fallback_noninteger", gap, n)
    chosen = [c for c, value in zip(options, x, strict=True) if value > 0.5]
    try:
        metrics = audit(chosen, config, settings, regimes)
    except ValueError:
        return Solution(greedy, baseline, baseline, "greedy_fallback_exact_audit", gap, n)
    if metrics.objective < baseline.objective:
        return Solution(greedy, baseline, baseline, "greedy_fallback_better_objective", gap, n)
    return Solution(chosen, metrics, baseline,
                    "solver_gap_target_met" if result.status == 0 else "solver_limit_feasible",
                    gap, n)
