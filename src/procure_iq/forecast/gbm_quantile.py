"""Histogram gradient boosting with independent quantile-loss objectives."""
from dataclasses import dataclass
from typing import Callable

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from procure_iq.forecast.base import bound_quantiles
from procure_iq.forecast.settings import ForecastSettings


def regressor(settings: ForecastSettings, mask: list[bool], loss: str,
              quantile: float | None = None, max_iter: int | None = None):
    # Avoid sklearn random validation/early-stopping splits on temporal observations.
    return HistGradientBoostingRegressor(
        loss=loss, quantile=quantile, max_iter=max_iter or settings.max_iter,
        max_leaf_nodes=settings.max_leaf_nodes, min_samples_leaf=settings.min_samples_leaf,
        learning_rate=settings.learning_rate, l2_regularization=settings.l2_regularization,
        categorical_features=mask, early_stopping=False, random_state=settings.seed,
    )


@dataclass
class QuantileGBM:
    task: str
    quantiles: tuple[float, ...]
    models: tuple

    @classmethod
    def fit(cls, matrix: np.ndarray, y: np.ndarray, quantiles: tuple[float, ...],
            task: str, settings: ForecastSettings, mask: list[bool],
            progress: Callable[[str], None] | None = None):
        models = []
        for q in quantiles:
            if progress:
                progress(f"training {task} histogram gradient boosting q={q}")
            model = regressor(settings,mask,"quantile",q)
            model.fit(matrix,y)
            models.append(model)
        return cls(task,quantiles,tuple(models))

    def predict(self, matrix: np.ndarray, capacity: np.ndarray | None = None) -> np.ndarray:
        raw = np.column_stack([model.predict(matrix) for model in self.models])
        return bound_quantiles(raw, capacity if self.task=="demand" else None,
                               minimum=0.0 if self.task=="demand" else 0.01)
