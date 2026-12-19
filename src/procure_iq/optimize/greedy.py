"""Feasible greedy comparator using the same choices and portfolio constraints."""
from procure_iq.core.config import AppConfig
from procure_iq.optimize.constraints import Choice, audit
from procure_iq.optimize.scenarios import Regime, cvar_loss
from procure_iq.optimize.settings import OptimizerSettings
from procure_iq.simulate.contracts import decimal


def greedy_allocate(options: list[Choice], config: AppConfig, settings: OptimizerSettings,
                    regimes: tuple[Regime, ...]) -> list[Choice]:
    alpha = decimal(config.optimize.alpha)
    aversion = decimal(config.risk.risk_aversion)
    ranked = sorted(options, key=lambda c: (
        -(c.expected_profit - aversion * cvar_loss(c.profits, regimes, alpha)) / c.capital,
        c.candidate.observation.row_id, c.units,
    ))
    chosen: list[Choice] = []
    current = audit(chosen, config, settings, regimes)
    used: set[str] = set()
    for option in ranked:
        if len(chosen) == config.optimize.max_active_positions:
            break
        key = option.candidate.observation.row_id
        if key in used:
            continue
        try:
            after = audit(chosen + [option], config, settings, regimes)
        except ValueError:
            continue
        if after.objective > current.objective:
            chosen.append(option)
            used.add(key)
            current = after
    return chosen
