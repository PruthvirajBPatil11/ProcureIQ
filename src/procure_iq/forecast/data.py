"""Verified training tables with immutable split definitions and approved input allowlist."""
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd

from procure_iq.features.contracts import (
    CATEGORICAL_COLUMNS, METADATA_COLUMNS, MODEL_COLUMNS, NUMERIC_COLUMNS, TARGET_COLUMNS,
)
from procure_iq.features.storage import verify_features


@dataclass(frozen=True)
class ForecastData:
    frame: pd.DataFrame
    labels: pd.DataFrame
    manifest: dict

    def positions(self, split: str) -> np.ndarray:
        return np.flatnonzero(self.frame["split"].to_numpy() == split)

    def features(self, positions: np.ndarray) -> pd.DataFrame:
        return self.frame.iloc[positions].loc[:, list(MODEL_COLUMNS)]


def normalize_inputs(frame: pd.DataFrame) -> pd.DataFrame:
    """Parse typed CSV values; preserve missing values; never include metadata/labels."""
    if not set(MODEL_COLUMNS).issubset(frame.columns):
        raise ValueError("missing approved model columns")
    result = frame.loc[:, list(MODEL_COLUMNS)].copy()
    for key in NUMERIC_COLUMNS:
        series = result[key]
        if pd.api.types.is_bool_dtype(series):
            result[key] = series.astype("float32")
        elif pd.api.types.is_numeric_dtype(series):
            result[key] = series.astype("float32")
        else:
            result[key] = pd.to_numeric(
                series.replace({"True": 1, "False": 0, "": np.nan}), errors="raise"
            ).astype("float32")
        if np.isinf(result[key].to_numpy()).any():
            raise ValueError(f"infinite input value: {key}")
    for key in CATEGORICAL_COLUMNS:
        result[key] = result[key].astype("string")
    return result


def load_forecast_data(path: Path) -> ForecastData:
    verify_features(path, deep=True)
    manifest = json.loads((path / "feature_manifest.json").read_text(encoding="utf-8"))
    if manifest["preview_only"]:
        raise ValueError("preview is not a training dataset")
    if manifest["model_columns"] != list(MODEL_COLUMNS) or (
        manifest["target_columns"] != list(TARGET_COLUMNS)
    ):
        raise ValueError("feature/target allowlist mismatch")
    frame = pd.read_csv(path/"features.csv.gz", low_memory=False)
    labels = pd.read_csv(path/"labels.csv.gz", low_memory=False)
    if len(frame) != manifest["rows"] or not frame["row_id"].equals(labels["row_id"]):
        raise ValueError("feature/label alignment mismatch")
    if set(frame.columns) != set(METADATA_COLUMNS) | set(MODEL_COLUMNS):
        raise ValueError("unexpected feature columns")
    raw = normalize_inputs(frame)
    frame = pd.concat([frame.loc[:, list(METADATA_COLUMNS)], raw], axis=1)
    for col in ("observed_at", "service_date"):
        frame[col] = pd.to_datetime(frame[col], utc=True)
    labels["label_available_at"] = pd.to_datetime(labels["label_available_at"], utc=True)
    labels["observed_at"] = pd.to_datetime(labels["observed_at"], utc=True)
    required = ["remaining_net_confirmed", "future_accepted_bookings", "future_cancellations",
                "future_cancellation_share", "final_market_quote"]
    if labels[required].isna().any().any() or not np.isfinite(labels[required].to_numpy()).all():
        raise ValueError("nonfinite required target")
    if ((labels["remaining_net_confirmed"] < 0) |
        (labels["remaining_net_confirmed"] > frame["remaining_capacity"])).any():
        raise ValueError("demand label exceeds available capacity")
    if not labels["future_cancellation_share"].between(0, 1).all():
        raise ValueError("invalid cancellation share")
    gross = labels["future_accepted_bookings"].to_numpy(dtype=float)
    cancelled = labels["future_cancellations"].to_numpy(dtype=float)
    confirmed = frame["confirmed"].to_numpy(dtype=float)
    exposure = confirmed + gross
    if (gross < 0).any() or (cancelled < 0).any() or (cancelled > exposure).any():
        raise ValueError("invalid cancellation exposure or quantity")
    if not np.allclose(exposure-cancelled, labels["final_confirmed"], rtol=0, atol=1e-8):
        raise ValueError("outcome quantity reconciliation mismatch")
    expected_share = np.divide(cancelled, exposure, out=np.zeros_like(exposure), where=exposure>0)
    if not np.allclose(expected_share, labels["future_cancellation_share"], rtol=0, atol=1e-8):
        raise ValueError("cancellation share reconciliation mismatch")
    if not np.array_equal(gross>0, labels["future_weighted_market_quote"].notna()):
        raise ValueError("price label eligibility mismatch")
    if not np.array_equal(np.maximum(0, gross-cancelled), labels["remaining_net_confirmed"]):
        raise ValueError("demand target reconciliation mismatch")
    return ForecastData(frame, labels, manifest)


def selection_calibration(
    data: ForecastData, fraction: float,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Split validation by target maturity; all leads for a service date stay together."""
    valid = data.positions("validation")
    days = np.sort(data.labels.iloc[valid]["label_available_at"].unique())
    if len(days) < 2:
        raise ValueError("validation needs at least two mature service dates")
    idx = max(1, min(len(days)-1, int(len(days)*(1-fraction))))
    boundary = pd.Timestamp(days[idx])
    dates = data.labels.iloc[valid]["label_available_at"]
    selection = valid[(dates < boundary).to_numpy()]
    calibration = valid[(dates >= boundary).to_numpy()]
    if not len(selection) or not len(calibration):
        raise ValueError("empty model-selection or calibration subset")
    test_start = pd.Timestamp(data.manifest["split_boundaries"]["test_start"])
    if data.labels.iloc[calibration]["label_available_at"].max() >= test_start:
        raise ValueError("calibration target crosses test boundary")
    return selection, calibration, boundary.isoformat()
