"""Shared prediction constraints and train-only categorical encoding."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from procure_iq.features.contracts import CATEGORICAL_COLUMNS, MODEL_COLUMNS


@dataclass
class FeatureEncoder:
    categories: dict[str, tuple[str, ...]]

    @classmethod
    def fit(cls, frame: pd.DataFrame):
        # Vocabulary from training only. NaN -> missing category, unseen -> NaN.
        categories = {
            key: tuple(sorted(str(x) for x in frame[key].dropna().unique()))
            for key in CATEGORICAL_COLUMNS
        }
        if any(len(values) > 254 for values in categories.values()):
            raise ValueError("too many categories for histogram estimator")
        return cls(categories)

    @property
    def categorical_mask(self) -> list[bool]:
        return [key in CATEGORICAL_COLUMNS for key in MODEL_COLUMNS]

    def transform(self, frame: pd.DataFrame) -> np.ndarray:
        selected = frame.loc[:, list(MODEL_COLUMNS)]
        result = np.empty((len(frame), len(MODEL_COLUMNS)), dtype=np.float32)
        for index, key in enumerate(MODEL_COLUMNS):
            if key in self.categories:
                codes = pd.Categorical(selected[key], categories=self.categories[key]).codes
                result[:, index] = np.where(codes >= 0, codes, np.nan)
            else:
                result[:, index] = selected[key].to_numpy(dtype=np.float32)
        return result


def bound_quantiles(prediction: np.ndarray, upper: np.ndarray | None = None,
                    minimum: float = 0.0) -> np.ndarray:
    """Non-crossing and physically valid quantiles; no access to future outcomes."""
    bounds = np.sort(np.asarray(prediction, dtype=float), axis=1)
    if bounds.ndim != 2 or not np.isfinite(bounds).all():
        raise ValueError("nonfinite prediction")
    bounds = np.maximum(bounds, minimum)
    if upper is not None:
        bounds = np.minimum(bounds, np.asarray(upper)[:, None])
    return bounds
