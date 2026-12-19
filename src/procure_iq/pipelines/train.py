"""Offline temporal forecasting: train, select, calibrate, then evaluate once on test."""
from dataclasses import asdict
import gzip
import io
import json
from pathlib import Path
import platform
import shutil
import tempfile
from typing import Callable

import joblib
import numpy as np
import pandas as pd
import sklearn
from threadpoolctl import threadpool_limits

from procure_iq.core.config import AppConfig
from procure_iq.data.simulator.storage import json_digest
from procure_iq.data.sources.priors import hash_file
from procure_iq.features.contracts import MODEL_COLUMNS
from procure_iq.forecast.base import FeatureEncoder
from procure_iq.forecast.bundle import (
    PredictionBundle, predict_cancellation, predict_quantile,
)
from procure_iq.forecast.cancellation import CancellationGBM, GroupCancellation
from procure_iq.forecast.conformal import LeadConformal
from procure_iq.forecast.data import load_forecast_data, selection_calibration
from procure_iq.forecast.gbm_quantile import QuantileGBM, regressor
from procure_iq.forecast.metrics import cancellation_metrics, quantile_metrics
from procure_iq.forecast.naive import NaiveQuantile
from procure_iq.forecast.settings import ForecastSettings

ARTIFACTS = ("models.joblib", "test_predictions.csv.gz", "metrics.json")
QUANTILES = (0.1, 0.5, 0.9)


def walk_forward(data, settings, progress):
    results = []
    boundary = pd.Timestamp(data.manifest["split_boundaries"]["validation_start"])
    cutoff = data.frame["observed_at"]
    mature = data.labels["label_available_at"]
    train = data.frame["split"] == "train"
    y = data.labels["remaining_net_confirmed"].to_numpy()
    for fold in range(settings.walk_forward_folds):
        stop = boundary - pd.Timedelta(
            days=(settings.walk_forward_folds-fold-1)*settings.walk_forward_days
        )
        start = stop - pd.Timedelta(days=settings.walk_forward_days)
        past = np.flatnonzero(train & (cutoff < start) & (mature < start))
        future = np.flatnonzero(train & (cutoff >= start) & (cutoff < stop) & (mature < stop))
        if not len(past) or not len(future):
            raise ValueError("walk-forward has empty cohort; adjust training history or settings")
        progress(f"walk-forward median diagnostic {fold+1}/{settings.walk_forward_folds}")
        a, b = data.features(past), data.features(future)
        encoder = FeatureEncoder.fit(a)
        model = regressor(settings, encoder.categorical_mask, "quantile", 0.5,
                          settings.walk_forward_max_iter)
        model.fit(encoder.transform(a), y[past])
        pred = np.clip(model.predict(encoder.transform(b)), 0, b["remaining_capacity"])
        naive = NaiveQuantile.fit(a, y[past], "demand", QUANTILES).predict(b)[:,1]
        results.append({
            "start": start.isoformat(), "end_exclusive": stop.isoformat(),
            "train_rows": len(past), "evaluation_rows": len(future),
            "latest_training_label": mature.iloc[past].max().isoformat(),
            "gbm_median_mae": float(np.abs(y[future]-pred).mean()),
            "seasonal_median_mae": float(np.abs(y[future]-naive).mean()),
        })
    return results


def train_forecasts(features: Path, output: Path, config: AppConfig,
                    settings: ForecastSettings, progress: Callable[[str], None] = print) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    if config.forecast.quantiles != QUANTILES or settings.interval_coverage != 0.8:
        raise ValueError("Phase 4 requires P10/P50/P90 and 80% interval target")
    progress("deep-verifying Phase 3 feature/label artifacts")
    data = load_forecast_data(features)
    if data.manifest["currency"] != config.budget.currency:
        raise ValueError("feature dataset and configured currency differ")
    train = data.positions("train")
    selection, calibration, boundary = selection_calibration(data, settings.calibration_fraction)
    test = data.positions("test")
    positions = {"train": train, "selection": selection, "calibration": calibration, "test": test}
    if any(not len(p) for p in positions.values()):
        raise ValueError("empty training/evaluation subset")
    past_label = data.labels.iloc[train]["label_available_at"].max()
    if past_label >= data.frame.iloc[selection]["observed_at"].min():
        raise ValueError("training labels overlap selection cutoffs")
    frames = {name: data.features(p) for name,p in positions.items()}
    demand = data.labels["remaining_net_confirmed"].to_numpy(dtype=float)
    price = data.labels["future_weighted_market_quote"].to_numpy(dtype=float)
    if np.isinf(price).any() or (price[np.isfinite(price)] <= 0).any():
        raise ValueError("price target must be positive or missing")
    cancellation = data.labels["future_cancellation_share"].to_numpy(dtype=float)
    exposure = (data.frame["confirmed"].to_numpy(dtype=float)
                + data.labels["future_accepted_bookings"].to_numpy(dtype=float))
    if (exposure < 0).any():
        raise ValueError("negative cancellation exposure")
    prices = {name: np.isfinite(price[p]) for name,p in positions.items()}
    covered = {name: exposure[p] > 0 for name,p in positions.items()}
    if any(not m.any() for m in (*prices.values(), *covered.values())):
        raise ValueError("missing eligible price or cancellation labels")
    encoder = FeatureEncoder.fit(frames["train"])
    mask = encoder.categorical_mask
    matrices = {name: encoder.transform(f) for name,f in frames.items()}
    a, x = frames["train"], matrices["train"]
    scores = {}
    selected = {}
    baseline = {}
    corrections = {}
    test_report = {}
    with threadpool_limits(limits=settings.threads):
        for task, y, eligible in (
            ("demand", demand, {n: np.ones(len(p), dtype=bool) for n,p in positions.items()}),
            ("price", price, prices),
        ):
            m = eligible["train"]
            candidates = {
                "seasonal" if task=="demand" else "current_quote":
                    NaiveQuantile.fit(a.iloc[m], y[train][m], task, QUANTILES),
            }
            if task == "demand":
                candidates["event_adjusted"] = NaiveQuantile.fit(
                    a.iloc[m], y[train][m], task, QUANTILES, event_adjusted=True,
                )
            candidates["hist_gradient_boosting"] = QuantileGBM.fit(
                x[m], y[train][m], QUANTILES, task, settings, mask, progress,
            )
            base_name = next(iter(candidates))
            baseline[task] = candidates[base_name]
            m = eligible["selection"]
            scores[task] = {
                name: quantile_metrics(
                    y[selection][m],
                    predict_quantile(model, frames["selection"], matrices["selection"])[m],
                    QUANTILES,
                )
                for name,model in candidates.items()
            }
            winner = min(scores[task], key=lambda n: scores[task][n]["mean_pinball_loss"])
            selected[task] = (winner, candidates[winner])
            progress(f"{task} selection winner: {winner}")
            m = eligible["calibration"]
            f = frames["calibration"]
            pred = predict_quantile(candidates[winner], f, matrices["calibration"])
            corrections[task] = LeadConformal.fit(
                y[calibration][m], pred[m], f["lead_days"].to_numpy()[m],
                settings.interval_coverage, settings.calibration_min_rows_per_lead,
            )
        m = covered["train"]
        progress("training exposure-weighted aggregate cancellation model")
        candidates = {
            "group_rate": GroupCancellation.fit(a.iloc[m], cancellation[train][m],
                                                  exposure[train][m]),
            "hist_gradient_boosting": CancellationGBM.fit(
                x[m], cancellation[train][m], exposure[train][m], settings, mask,
            ),
        }
        baseline["cancellation"] = candidates["group_rate"]
        m = covered["selection"]
        scores["cancellation"] = {
            name: cancellation_metrics(
                cancellation[selection][m], predict_cancellation(
                    model, frames["selection"], matrices["selection"],
                )[m], exposure[selection][m],
            )
            for name,model in candidates.items()
        }
        winner = min(scores["cancellation"],
                     key=lambda n: scores["cancellation"][n]["weighted_brier"])
        selected["cancellation"] = (winner, candidates[winner])
        progress(f"cancellation selection winner: {winner}")
        folds = walk_forward(data, settings, progress)
        bundle = PredictionBundle(
            encoder, selected["demand"][1], selected["price"][1],
            selected["cancellation"][1], corrections["demand"], corrections["price"],
            settings.threads,
        )
        # No test score has been computed or used to fit or choose any model.
        progress("evaluating locked bundle against held-out test labels")
        f, matrix = frames["test"], matrices["test"]
        predictions = bundle.predict(f)
        for task,y,eligible in (
            ("demand", demand, np.ones(len(test),dtype=bool)),
            ("price", price, prices["test"]),
        ):
            pred = predictions[[f"{task}_p10",f"{task}_p50",f"{task}_p90"]].to_numpy()
            raw = predict_quantile(selected[task][1], f, matrix)
            simple = predict_quantile(baseline[task], f, matrix)
            entry = {
                "calibrated": quantile_metrics(y[test][eligible],pred[eligible],QUANTILES),
                "raw": quantile_metrics(y[test][eligible],raw[eligible],QUANTILES),
                "fixed_baseline": quantile_metrics(y[test][eligible],simple[eligible],QUANTILES),
                "by_lead_and_type": {},
            }
            for typ in f["product_type"].unique():
                for lead in sorted(f["lead_days"].unique()):
                    g = eligible & (f["product_type"]==typ).to_numpy(dtype=bool) & (
                        f["lead_days"].to_numpy()==lead
                    )
                    if g.any():
                        entry["by_lead_and_type"][f"{typ}:{int(lead)}"] = quantile_metrics(
                            y[test][g],pred[g],QUANTILES,
                        )
            test_report[task] = entry
        m = covered["test"]
        cp = predictions["cancellation_share"].to_numpy()
        cb = predict_cancellation(baseline["cancellation"],f,matrix)
        test_report["cancellation"] = {
            "selected": cancellation_metrics(cancellation[test][m],cp[m],exposure[test][m]),
            "fixed_baseline": cancellation_metrics(cancellation[test][m],cb[m],exposure[test][m]),
            "by_lead_and_type": {},
        }
        for typ in f["product_type"].unique():
            for lead in sorted(f["lead_days"].unique()):
                g = m & (f["product_type"]==typ).to_numpy(dtype=bool) & (
                    f["lead_days"].to_numpy()==lead
                )
                if g.any():
                    test_report["cancellation"]["by_lead_and_type"][f"{typ}:{int(lead)}"] = (
                        cancellation_metrics(cancellation[test][g],cp[g],exposure[test][g])
                    )
    metrics = {
        "provenance": data.manifest["provenance"],
        "counts": {name: len(p) for name,p in positions.items()},
        "purged_rows_excluded": len(data.positions("purged")),
        "price_eligible_rows": {name: int(m.sum()) for name,m in prices.items()},
        "cancellation_eligible_rows": {name: int(m.sum()) for name,m in covered.items()},
        "validation_calibration_boundary": boundary,
        "selection_metric": {"demand":"mean_pinball_loss","price":"mean_pinball_loss",
                             "cancellation":"weighted_brier"},
        "selected_models": {k:v[0] for k,v in selected.items()},
        "candidate_selection": scores,
        "calibration": {name: asdict(c) for name,c in corrections.items()},
        "walk_forward_training_only": folds,
        "held_out_test": test_report,
    }
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".forecast-",dir=output.parent))
    try:
        joblib.dump(bundle,temp/"models.joblib",compress=3)
        ids = data.frame.iloc[test][["row_id","product_id","service_date","observed_at",
                                    "currency","product_type","lead_days"]].copy()
        ids["service_date"] = ids["service_date"].dt.strftime("%Y-%m-%d")
        ids["observed_at"] = ids["observed_at"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        ids["lead_days"] = ids["lead_days"].astype(int)
        with (temp/"test_predictions.csv.gz").open("wb") as raw:
            with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as compressed:
                with io.TextIOWrapper(compressed,encoding="utf-8",newline="") as handle:
                    pd.concat([ids,predictions],axis=1).to_csv(
                        handle,index=False,float_format="%.6f",lineterminator="\n",
                    )
        (temp/"metrics.json").write_text(
            json.dumps(metrics,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8",
        )
        manifest = {
            "status":"completed", "schema_version":1, "provenance":data.manifest["provenance"],
            "feature_set_id":data.manifest["feature_set_id"], "dataset_id":data.manifest["dataset_id"],
            "config_hash":config.fingerprint, "forecast_settings":settings.model_dump(mode="json"),
            "versions":{"python":platform.python_version(),"scikit_learn":sklearn.__version__,
                        "numpy":np.__version__,"pandas":pd.__version__,"joblib":joblib.__version__},
            "feature_columns":list(MODEL_COLUMNS), "quantiles":list(QUANTILES),
            "currency":data.manifest["currency"], "selected_models":metrics["selected_models"],
            "counts":metrics["counts"], "split_boundaries":data.manifest["split_boundaries"],
            "validation_calibration_boundary":boundary, "test_prediction_rows":len(test),
            "files":{name:{"bytes":(temp/name).stat().st_size,"sha256":hash_file(temp/name)}
                     for name in ARTIFACTS},
            "limitations":["synthetic only; observed demand proxy, not uncensored demand",
                           "price conditional on accepted future bookings",
                           "cancellation is aggregate share; no individual probabilities",
                           "conformal widening does not guarantee coverage under temporal drift",
                           "joblib can execute code; locally generated trusted artifacts only"],
        }
        manifest["forecast_id"] = json_digest(manifest)
        (temp/"forecast_manifest.json").write_text(
            json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="utf-8",
        )
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise


def verify_forecasts(output: Path) -> dict:
    manifest = json.loads((output/"forecast_manifest.json").read_text(encoding="utf-8"))
    ident = manifest.pop("forecast_id")
    if json_digest(manifest) != ident or set(manifest["files"]) != set(ARTIFACTS):
        raise ValueError("forecast manifest fingerprint or file set mismatch")
    for name,info in manifest["files"].items():
        path = output/name
        if path.stat().st_size != info["bytes"] or hash_file(path) != info["sha256"]:
            raise ValueError(f"forecast artifact integrity mismatch: {name}")
    return {"status":"verified","forecast_id":ident,"files":len(ARTIFACTS),
            "test_prediction_rows":manifest["test_prediction_rows"]}
