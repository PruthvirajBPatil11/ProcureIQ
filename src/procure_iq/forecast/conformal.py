"""Split conformal interval widening by lead, with pooled small-group fallback."""
from dataclasses import dataclass
from math import ceil

import numpy as np


def correction(y: np.ndarray, prediction: np.ndarray, coverage: float) -> float:
    if len(y)==0:
        raise ValueError("missing calibration labels")
    # Widen-only split conformal score, finite-sample order statistic.
    scores = np.maximum(0,np.maximum(prediction[:,0]-y, y-prediction[:,-1]))
    rank = min(len(scores),ceil((len(scores)+1)*coverage))
    return float(np.partition(scores,rank-1)[rank-1])


@dataclass
class LeadConformal:
    pooled: float
    by_lead: dict[int,float]
    coverage: float

    @classmethod
    def fit(cls, y: np.ndarray, prediction: np.ndarray, leads: np.ndarray,
            coverage: float, min_rows: int):
        pooled = correction(y,prediction,coverage)
        by_lead = {int(k):correction(y[leads==k],prediction[leads==k],coverage)
                   for k in np.unique(leads) if (leads==k).sum()>=min_rows}
        return cls(pooled,by_lead,coverage)

    def apply(self,prediction: np.ndarray,leads: np.ndarray,
              upper: np.ndarray | None = None, minimum: float = 0.0) -> np.ndarray:
        result = np.array(prediction,copy=True)
        width = np.array([self.by_lead.get(int(k),self.pooled) for k in leads])
        result[:,0] = np.maximum(minimum,result[:,0]-width)
        result[:,-1] += width
        if upper is not None:
            result[:,-1] = np.minimum(result[:,-1],upper)
        return result
