# Manager ML forecasting — v1

## What changed

The clean five-page manager workspace is unchanged except for a demand-engine selector on Buying. The existing deterministic scenario simulator remains available; the new default in the browser is **ML forecast (demo)**. The API defaults to simulation for backward compatibility; explicitly submit `forecast_mode: "ml"` to generate an ML plan.

Both modes feed the same 20-scenario integer-lot optimizer, INR budget / exposure caps, CVaR constraints, performance feedback and human approval. Confirming only records a simulated purchase. Groq, if configured, selects presentation wording and section order, not predictions, numbers or purchases. No new secrets are required.

## Inputs and labels

| Source | Actual content and purpose |
|---|---|
| `datasets/india_market_calendar/v1/city_month_seasonality.csv` | Historical DGCA-derived passenger-arrival indices from comparable 2024–25 observations. 100 means that scope's historical average. Proxy for travel, not hotel occupancy. |
| `route_month_seasonality.csv` (same folder) | Historical passenger indices for directed routes. Existing candidate selection uses up to two incoming routes per market/date by historical traffic. |
| `event_calendar.csv` (same folder) | Public/curated 2024–28 calendar; dated, national, local and uncertain windows. Only overlapping known calendar entries are features at inference. |
| `datasets/hotel_catalog/v1/hotels.csv` | 45 named properties; simulated purchase costs, not bookings/rates. Three hotel alternatives share one destination/date demand estimate (no double-counting). |
| `datasets/manager_forecast/v1/synthetic_bookings.csv.gz` | Explicitly synthetic training records (12,825 rows). Each row includes service date, product scope, features, split, gross addressable units, gross resale/acquisition price ratio, cancellation share, and synthetic label provenance. |

No TBO bookings, supplier prices, searches or actual cancellation outcomes have been supplied. Training labels were generated with documented assumptions in `scripts/train_manager_forecast.py`: a starting demand of 25 room-nights or 30 seats, modest city effects, monthly passenger index, weekend/lead effects, random correlated noise, and hypothetical local/national/uncertain calendar effects. These assumptions define synthetic outcomes only; ML learns their statistical relationships. The calendar is retrospective and not point-in-time evidence for historical dates. No actual uplift was measured from a festival.

## Models

Nine independent scikit-learn gradient-boosted decision-tree regressors: P10/P50/P90 for each of (1) gross addressable demand, (2) gross selling-price-to-acquisition-cost ratio, (3) cancellation share. Inputs are destination and origin one-hot encodings, flight/hotel flag, cyclic month/day-of-week, weekend, real historical passenger index, planning lead days, and three overlapping calendar flags. No live PredictHQ event changes the numerical forecasts yet; it remains a review alert. Individual festival names appear in source-backed explanations, not as independently estimated festival effects.

Parameters: 65 trees, max depth 3, learning rate 0.08, minimum leaf size 25, quantile loss (0.1/0.5/0.9), seed 20261223. Shallow trees + minimum leaf size reduce very specific splits on small cohorts; learning rate shrinks each tree's update; quantile loss estimates an uncertainty range instead of a single average. These are reasonable chosen demo parameters, not an exhaustive hyperparameter search or a mathematically perfect model.

Training (8,955 samples): service dates 2024–25. Validation (2,340): January–June 2026. Test (1,530): July–October 2026. No synthetic test label is used to fit a model; a static retrospective feature snapshot is common to the splits. Metrics are synthetic-only, not evidence of prospective commercial performance.

| Synthetic test target | P50 MAE | Constant train-median MAE | P10–P90 coverage |
|---|---:|---:|---:|
| Gross demand (units) | 6.398 | 7.715 | 77.25% |
| Gross price / cost ratio | 0.08925 | 0.09305 | 78.17% |
| Cancellation share | 3.079 percentage points | 3.381 percentage points | 78.95% |

The comparison is to a constant train-median baseline, NOT a direct comparison against the full original scenario simulator. Quantiles are monotonically sorted and bounded. Coverage is measured, not guaranteed or separately calibrated. The 20 scenarios start from interpolated marginal quantiles with simple outer-tail extrapolation, pairing low price/demand with higher cancellations. The two lowest ranks are further stressed with the original simulator’s first two adverse demand, price and cancellation factors applied to the ML median, retaining the worse outcome. This preserves explicit stress testing even if synthetic ML intervals are optimistic. The remaining 18 use the quantile grid. Equal weights and dependence are risk-policy assumptions, not learned joint probabilities or calibrated tail frequencies. Units are floored only after cancellation adjustment because a partial room-night/seat cannot be procured. Monetary values are integer paise; fee deductions use existing policy. Optimization considers candidate lot sizes 5, 10 and 20, not arbitrary demand quantity. The displayed demand quantiles precede risk optimization and any manager feedback.

## Runtime and security

`src/procure_iq/manager/forecast.py` evaluates exported JSON trees, avoiding pickle deserialization, runtime scikit-learn installs, or fitting on a button click. Model file hash, feature schema, version, tree structure, and market snapshot hash are checked. Missing or incompatible model rejects ML requests (503); explicitly use the original simulator instead. Model digest is bound to the plan and verified again on approval; previously saved simulation plans retain compatibility. The hash manifest detects accidental corruption, not an adversary able to replace both the manifest and model. Keep trusted artifact distribution.

Each plan contains forecast mode (ML in inputs; absent means original simulation), model version, model SHA-256 for ML, and per-position ML quantiles. The calendar, hotel catalog, policy, feedback and ledger are rechecked on approval. Existing settled/reconciled outcome feedback remains separate from the trained model; it does not retrain the model automatically. Buying corrections use settled history from the corresponding engine only; Performance continues to report aggregate recorded results across both engines.

## Apply and run (Windows)

1. Extract the patch ZIP, open its `ProcureIQ-Clean` folder, copy the **contents** into your existing `E:\ProcureIQ-Clean`, merge folders and replace duplicate files. Do NOT delete the existing folder or reset .env, .git, Docker volumes, credentials, wheelhouse or database.
2. In PowerShell:

   ```powershell
   cd E:\ProcureIQ-Clean
   docker compose up -d --build
   docker compose ps
   ```

3. Open your configured localhost port (8000 or 8001). Reload (Ctrl+F5). Buying → choose horizon and budget → choose ML forecast (demo) → Find purchases. Check ML · synthetic-trained in the result and the quantiles in the reasoning. Change engine to Original simulation and generate again to compare. Do not approve if you are just comparing drafts.

The bundled artifact is pre-trained. Docker already copies datasets and source; no runtime dependency or Docker Compose change needed.

## Optional retraining and testing

From the clean project folder, with Python 3.12:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,forecast-training]"
python scripts/train_manager_forecast.py
python -m unittest discover -s tests -q
docker compose up -d --build
```

Trainer rewrites model, compressed synthetic dataset, metrics and hash manifest. It uses a fixed seed, split, feature schema and pinned scikit-learn version. Floating-point/solver/library versions may affect reproducibility across platforms. Avoid concurrent model replacement while the server runs. Refresh/retrain when source snapshot changes; older ML drafts must be regenerated. Do not tune using the test set; for a new version reserve independent holdout dates.

## Path to actual production forecasting

Obtain lawful, anonymized commercial booking history with date-known availability, searches, quotes, cancellations, hotel/route IDs and time of original decision. Replace synthetic outcomes and use point-in-time event/market joins; measure hotel/flight errors, quantile coverage, calibration, and event-specific effects on independent held-out periods. Evaluate decisions and realized incremental contribution vs existing procurement policy in shadow mode. Only then consider operational money commitments and real supplier integrations. The current ML pilot proves the pipeline, not real demand accuracy or assured profit.

## Verification evidence

- `docs/evidence/manager_ml_training.txt`: training results and holdout metrics.
- `docs/evidence/manager_ml_tests.txt`: full final 64-test regression suite.
- `docs/evidence/manager_ml_horizons.txt`: all eight mode/horizon combinations on an isolated ₹100,000 balanced-budget draft, as-of 2026-12-23. Both engines passed budget and modeled CVaR checks; no purchases were recorded. Expected contribution and tail loss are simulated estimates, not actual earnings.
- Docker image execution and the live browser were not tested here; the existing Dockerfile copies the new data and source, and no runtime dependency changes are needed.
