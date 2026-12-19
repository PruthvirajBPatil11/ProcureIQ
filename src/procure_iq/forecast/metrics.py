"""Proper quantile scoring, observable proxy point errors and aggregate cancellation scores."""
import numpy as np


def quantile_metrics(y: np.ndarray, prediction: np.ndarray, quantiles: tuple[float,...]) -> dict:
    if not len(y):
        raise ValueError("empty metric cohort")
    errors = y[:,None]-prediction
    q = np.array(quantiles)
    losses = np.maximum(q*errors,(q-1)*errors).mean(axis=0)
    median = prediction[:,quantiles.index(0.5)]
    denom = float(np.abs(y).sum())
    return {
        "rows": len(y), "mean_pinball_loss": float(losses.mean()),
        "pinball_by_quantile": {str(k):float(v) for k,v in zip(quantiles,losses)},
        "mae": float(np.abs(y-median).mean()),
        "wape": float(np.abs(y-median).sum()/denom) if denom else None,
        "interval_coverage": float(((y>=prediction[:,0]) & (y<=prediction[:,-1])).mean()),
        "mean_interval_width": float((prediction[:,-1]-prediction[:,0]).mean()),
    }


def cancellation_metrics(y: np.ndarray,pred: np.ndarray,weight: np.ndarray) -> dict:
    if not len(y) or not weight.sum():
        raise ValueError("empty cancellation exposure")
    # Grouped Brier: expected row-level binary score from aggregate cancellation/exposure counts.
    brier = y*(1-pred)**2+(1-y)*pred**2
    return {
        "rows": len(y), "exposure_units": float(weight.sum()),
        "weighted_brier": float(np.average(brier,weights=weight)),
        "weighted_mae": float(np.average(np.abs(y-pred),weights=weight)),
        "observed_share": float(np.average(y,weights=weight)),
        "predicted_share": float(np.average(pred,weights=weight)),
    }
