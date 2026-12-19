"""Evaluate budgets independently; finite differences are not MILP dual prices."""
from decimal import Decimal
from collections.abc import Callable

from procure_iq.core.config import AppConfig
from procure_iq.optimize.cvar_milp import Solution
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.simulate.contracts import cents


def with_budget(config: AppConfig, budget: Decimal) -> AppConfig:
    return AppConfig.model_validate(config.model_dump() | {
        "budget": {"amount": budget, "currency": config.budget.currency},
    })


def sweep(config: AppConfig, settings: OptimizerSettings,
          solve_at: Callable[[AppConfig], Solution]):
    previous = None
    for multiplier in settings.budget_multipliers:
        budget = cents(config.budget.amount * multiplier)
        if previous and budget <= previous[0]:
            raise ValueError("rounded sweep budgets must strictly increase")
        active = with_budget(config, budget)
        result = solve_at(active)
        marginal = ((result.metrics.expected_profit - previous[1]) / (budget - previous[0])
                    if previous else None)
        yield multiplier, active, result, marginal
        previous = (budget, result.metrics.expected_profit)
