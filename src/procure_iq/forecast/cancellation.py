"""Predict aggregate cancellation share, not individual binary probabilities."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from procure_iq.forecast.gbm_quantile import regressor
from procure_iq.forecast.naive import group_keys
from procure_iq.forecast.settings import ForecastSettings


@dataclass
class GroupCancellation:
    rates: dict[str,float]
    fallback: float

    @classmethod
    def fit(cls, frame: pd.DataFrame, y: np.ndarray, exposures: np.ndarray):
        keys = group_keys(frame)
        rates = {}
        for k in np.unique(keys):
            mask = keys==k
            if exposures[mask].sum():
                rates[k] = float(np.average(y[mask], weights=exposures[mask]))
        return cls(rates,float(np.average(y,weights=exposures)))

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        return np.array([self.rates.get(k,self.fallback) for k in group_keys(frame)])


@dataclass
class CancellationGBM:
    model: object

    @classmethod
    def fit(cls, matrix: np.ndarray, y: np.ndarray, weight: np.ndarray,
            settings: ForecastSettings, mask: list[bool]):
        model = regressor(settings,mask,"squared_error")
        model.fit(matrix,y,sample_weight=weight)
        return cls(model)

    def predict(self, matrix: np.ndarray) -> np.ndarray:
        return np.clip(self.model.predict(matrix),0,1)
