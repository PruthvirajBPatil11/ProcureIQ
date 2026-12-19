"""Local, version-checked inference artifact. Never deserialize untrusted pickle files."""
from dataclasses import dataclass
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd
import sklearn
from threadpoolctl import threadpool_limits

from procure_iq.forecast.base import FeatureEncoder
from procure_iq.forecast.cancellation import CancellationGBM
from procure_iq.forecast.conformal import LeadConformal
from procure_iq.forecast.data import normalize_inputs
from procure_iq.forecast.gbm_quantile import QuantileGBM


def predict_quantile(model, frame, matrix):
    if isinstance(model, QuantileGBM):
        return model.predict(matrix, frame["remaining_capacity"].to_numpy())
    return model.predict(frame)


def predict_cancellation(model, frame, matrix):
    return model.predict(matrix if isinstance(model, CancellationGBM) else frame)


PREDICTION_COLUMNS = (
    "demand_p10", "demand_p50", "demand_p90",
    "price_p10", "price_p50", "price_p90", "cancellation_share",
)


@dataclass
class PredictionBundle:
    encoder: FeatureEncoder
    demand: object
    price: object
    cancellation: object
    demand_calibration: LeadConformal
    price_calibration: LeadConformal
    threads: int

    def predict(self, raw: pd.DataFrame) -> pd.DataFrame:
        frame = normalize_inputs(raw)
        capacity = frame["remaining_capacity"].to_numpy()
        leads = frame["lead_days"].to_numpy()
        if not len(frame) or not np.isfinite(capacity).all() or (capacity < 0).any():
            raise ValueError("nonempty valid remaining capacity is required")
        if not np.isfinite(leads).all() or (leads <= 0).any():
            raise ValueError("positive finite lead is required")
        with threadpool_limits(limits=self.threads):
            matrix = self.encoder.transform(frame)
            demand = self.demand_calibration.apply(
                predict_quantile(self.demand, frame, matrix), leads, capacity,
            )
            price = self.price_calibration.apply(
                predict_quantile(self.price, frame, matrix), leads, minimum=0.01,
            )
            cancellation = predict_cancellation(self.cancellation, frame, matrix)
        values = np.column_stack((demand, price, cancellation))
        if not np.isfinite(values).all():
            raise ValueError("nonfinite prediction")
        return pd.DataFrame(values, columns=PREDICTION_COLUMNS, index=raw.index)


def load_local_bundle(path: Path, *, trust_local_artifact: bool = False) -> PredictionBundle:
    if not trust_local_artifact:
        raise ValueError("pickle is executable; explicit trust of locally generated artifact required")
    from procure_iq.pipelines.train import verify_forecasts

    verify_forecasts(path)
    manifest = json.loads((path/"forecast_manifest.json").read_text(encoding="utf-8"))
    if manifest["versions"]["scikit_learn"] != sklearn.__version__:
        raise ValueError("scikit-learn version differs; retrain in this environment")
    bundle = joblib.load(path/"models.joblib")
    if not isinstance(bundle, PredictionBundle):
        raise ValueError("invalid prediction bundle")
    return bundle
