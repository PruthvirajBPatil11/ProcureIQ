
"""Ports for data, forecasting and allocation; implementations in later phases."""

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Protocol, TypeVar

from .config import AppConfig
from .domain import Opportunity, Playbook, Scenario

Record = Mapping[str, object]
TFeatures = TypeVar("TFeatures", contravariant=True)


class DataSource(Protocol):
    def records(self, config: AppConfig) -> Iterable[Record]:
        """Read or generate point-in-time canonical records."""
        ...


class Forecaster(Protocol[TFeatures]):
    def fit(self, features: TFeatures, targets: Sequence[float]) -> None:
        """Fit from historical features and observations."""
        ...

    def predict_quantiles(
        self, features: TFeatures, quantiles: Sequence[float]
    ) -> Mapping[float, Sequence[float]]:
        """Return a prediction vector for every requested quantile."""
        ...


class Allocator(Protocol):
    def plan(
        self,
        opportunities: Sequence[Opportunity],
        scenarios: Sequence[Scenario],
        budget: Decimal,
        config: AppConfig,
    ) -> Playbook:
        """Return a feasible playbook or fail explicitly."""
        ...
