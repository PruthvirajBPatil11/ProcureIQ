# Phase 4 forecast contract

## Three targets, one observed feature contract
The input is the 56 approved columns from Phase 3 at a particular product and decision cutoff.
Do not train on metadata IDs, future labels, oracle outcomes, purged rows or service-date identifiers.
The four categorical columns are mapped to integer codes using only training vocabulary; unknown
categories are missing, not inferred. Numeric missingness is handled natively by histogram trees.
The targets come from the separately verified label table:

| Task | Target | Constraint / eligibility |
|---|---|---|
| Demand | max(0, final confirmed minus confirmed at cutoff) | 0 to remaining capacity; observed censored proxy, not latent demand |
| Price | future accepted-booking-weighted market quote | Positive; fit and score only where future accepted bookings exist |
| Cancellation | future cancellations / (confirmed at cutoff + future accepted bookings) | 0 to 1, positive exposure cohort, weight by exposure |

Price is a quote proxy, not actual payment or supplier cost. Forecasts for rows with no future
accepted bookings are conditional estimates, not evaluated realized prices. Cancellation is a
product/checkpoint aggregate share, not individual customer-level probability or independent
Bernoulli draws. Same products/service dates recur across lead checkpoints.

## Model selection and evaluation
1. Deep verify artifact hash, schema, row alignment and temporal split.
2. Fit encoder and all candidate models on Phase 3 train cohort. Demand candidates: seasonal
   prior-year proxy with grouped fallback and residual quantiles, event-adjusted variant, and
   scikit-learn histogram gradient boosting (HGB) with separate pinball objectives for q=.1,.5,.9.
   Price candidates: current quote plus training residual quantiles, and quantile HGB.
   Cancellation candidates: grouped exposure-weighted share and exposure-weighted HGB regression.
3. Divide validation by label availability (service date) for selection vs calibration;
   all validation rows on each maturity date belong to one subset. Choose minimum mean pinball
   for quantile tasks, minimum exposure-weighted grouped Brier for cancellation. Ties take the
   earlier/simple candidate. No random internal early stopping.
4. Calibrate selected demand and price bounds on the later validation maturity subset.
   Compute max(0, lower - actual, actual - upper), choose finite-sample 80% rank, pool small lead
   groups; widen only. Sort and clip predictions to physical constraints; median unchanged by
   calibration. Calibrated P10/P90 are central interval endpoints, not exact marginal quantiles.
   Date dependence and distribution drift invalidate any universal 80% coverage guarantee.
5. Report final held-out test once: calibrated and raw quantile scores, fixed uncalibrated baseline,
   MAE, WAPE (null if zero denominator), inclusive coverage, interval width; group by type/lead.
   Cancellation weighted Brier = exposure-weighted mean of y(1-p)^2 + (1-y)p^2, with y aggregate
   share and p predicted share; weighted MAE and observed/predicted share also recorded.
6. Two expanding walk-forward folds within the training cohort only: fit at each earlier cutoff
   using mature labels strictly before fold start; evaluate mature labels within the future
   window. Compare median-only HGB and seasonal proxy MAE. These diagnostics are not used to tune
   final models or evaluate price/cancellation. This does not constitute a full trading backtest.

## Artifact layout
```
data/models/forecast-v1/
  forecast_manifest.json  # source IDs, settings, runtime versions, counts, hash and file sizes
  models.joblib           # trusted local bundle; encoder, selected models, calibration
  metrics.json            # model selection, folds, calibration, held-out evaluation
  test_predictions.csv.gz # held-out keys + forecasts; no future actuals
```
Atomic directory publishing rejects overwrite. Verify without deserializing; SHA-256 does not
provide publisher authentication. Joblib is executable serialization: use only self-generated
trusted files. Python API `load_local_bundle(path, trust_local_artifact=True)` verifies hashes
and matching scikit-learn version before loading; `bundle.predict(frame)` uses only approved
input columns. Retrain in the deployment environment. No serving endpoint in this phase.
Dependency ranges, not a cross-platform lock; floating-point/runtime versions may change results.
