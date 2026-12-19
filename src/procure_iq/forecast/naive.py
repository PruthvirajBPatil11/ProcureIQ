"""Train-fitted seasonal/event heuristics and empirical residual quantiles."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from procure_iq.forecast.base import bound_quantiles


def group_keys(frame: pd.DataFrame) -> np.ndarray:
    return np.char.add(
        np.char.add(frame["product_type"].to_numpy(dtype=str), ":"),
        frame["lead_days"].astype(int).to_numpy(dtype=str),
    )


@dataclass
class NaiveQuantile:
    task: str
    event_adjusted: bool
    group_center: dict[str, float]
    global_center: float
    group_residuals: dict[str, np.ndarray]
    global_residuals: np.ndarray
    quantiles: tuple[float, ...]

    def center(self, frame: pd.DataFrame) -> np.ndarray:
        keys = group_keys(frame)
        fallback = np.array([self.group_center.get(k, self.global_center) for k in keys])
        if self.task == "price":
            return frame["market_quote"].to_numpy(dtype=float)
        prior = frame["prior_year_remaining_net"].to_numpy(dtype=float)
        base = np.where(np.isfinite(prior), prior, fallback)
        if self.event_adjusted:
            base *= frame["announced_demand_multiplier"].to_numpy(dtype=float)
        return np.clip(base, 0, frame["remaining_capacity"].to_numpy(dtype=float))

    @classmethod
    def fit(cls, frame: pd.DataFrame, y: np.ndarray, task: str,
            quantiles: tuple[float, ...], event_adjusted: bool = False):
        keys = group_keys(frame)
        centers = {k: float(np.median(y[keys==k])) for k in np.unique(keys)}
        model = cls(task, event_adjusted, centers, float(np.median(y)), {},
                    np.zeros(len(quantiles)), quantiles)
        residual = y-model.center(frame)
        model.global_residuals = np.quantile(residual,quantiles)
        model.group_residuals = {
            k: np.quantile(residual[keys==k],quantiles) for k in np.unique(keys)
        }
        return model

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        resid = np.stack([self.group_residuals.get(k,self.global_residuals)
                          for k in group_keys(frame)])
        raw = self.center(frame)[:,None]+resid
        return bound_quantiles(raw,frame["remaining_capacity"].to_numpy()
                               if self.task=="demand" else None,
                               minimum=0.0 if self.task=="demand" else 0.01)
