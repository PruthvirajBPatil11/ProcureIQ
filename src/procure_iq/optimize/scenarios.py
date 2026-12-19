"""Stratified, compressed market-wide quantile regimes (not a fitted joint law)."""
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.opportunity.scoring import floor_units


@dataclass(frozen=True, slots=True)
class Regime:
    demand_index: int
    price_index: int
    count: int

    @property
    def name(self) -> str:
        return f"d{self.demand_index}_p{self.price_index}"


def market_regimes(settings: OpportunitySettings, n: int) -> tuple[Regime, ...]:
    """Largest-remainder stratification; each regime is identical across positions."""
    levels = list(product(range(3), repeat=2))
    exact = [settings.scenario_weights[i] * settings.scenario_weights[j] * n
             for i, j in levels]
    counts = [floor_units(v) for v in exact]
    order = sorted(range(9), key=lambda k: (-(exact[k] - counts[k]), k))
    for k in order[:n - sum(counts)]:
        counts[k] += 1
    if min(counts) == 0:
        raise ValueError("scenario count too small to represent every configured regime")
    return tuple(Regime(i, j, count) for (i, j), count in zip(levels, counts, strict=True))


def mean(values: tuple[Decimal, ...], regimes: tuple[Regime, ...]) -> Decimal:
    if len(values) != len(regimes):
        raise ValueError("scenario dimension mismatch")
    return sum(v * r.count for v, r in zip(values, regimes, strict=True)) / sum(
        r.count for r in regimes)


def cvar_loss(profits: tuple[Decimal, ...], regimes: tuple[Regime, ...],
              alpha: Decimal) -> Decimal:
    """Average non-negative loss in the worst (1-alpha) probability mass."""
    if len(profits) != len(regimes) or not 0 < alpha < 1:
        raise ValueError("invalid CVaR input")
    tail = Decimal(sum(r.count for r in regimes)) * (1 - alpha)
    remaining = tail
    total = Decimal(0)
    for loss, count in sorted(
        ((max(Decimal(0), -p), r.count) for p, r in zip(profits, regimes, strict=True)),
        reverse=True,
    ):
        take = min(remaining, Decimal(count))
        total += take * loss
        remaining -= take
        if remaining == 0:
            break
    return total / tail
