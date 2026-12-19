# Phase 4 — offline probabilistic demand, price and cancellation forecasts

## Implemented
- Fit train-only feature vocabulary and numerical inputs from the verified Phase 3 data.
- Compare seasonal and event-adjusted demand baselines, current quote price baseline, grouped
  cancellation-share baseline, and histogram gradient boosting. Train three independent quantile
  regressors each for demand and price plus one weighted cancellation regressor.
- Select models on the earlier validation maturity cohort and calibrate quantile intervals on
  the later cohort. Two expanding-window demand median diagnostics use training history only.
- Lock bundle before held-out test scoring. Keep demand intervals within observable available
  capacity, price intervals positive and cancellation shares in [0,1].
- Publish selected model bundle, manifest, metrics and prediction-only gzip CSV atomically.
  Hash verification does not deserialize the model. Require explicit trust for joblib loading.
- Add runnable CLI, configuration, tests, decision record and measured evidence. All earlier
  phases, data and tools remain intact.

## Full local synthetic run
| Cohort | Rows |
|---|---:|
| Training | 346,500 |
| Validation model selection | 16,506 |
| Validation calibration | 27,720 |
| Held-out test | 44,226 |
| Purged (excluded) | 24,948 |
| Total source feature rows | 459,900 |

Selection/calibration maturity boundary 2026-08-07 UTC. Validation starts 2026-06-22 UTC,
test starts 2026-09-20 UTC; source ends 2026-12-19 exclusive. The validation split is
by service-date maturity rather than equal row count. Features are all cutoff-safe; validation
cohorts may share earlier cutoff dates, but their target service dates are disjoint.
43,983 test rows were price eligible. 44,226 cancellation rows have positive exposure.
All dates are from the simulator; rows are product/checkpoint pairs, not unique customers.

## Held-out test metrics (lower errors are better)
| Task / metric | Fixed uncalibrated baseline | Selected model (calibrated where applicable) |
|---|---:|---:|
| Demand MAE, units | 4.4097 | 2.9962 |
| Demand WAPE | 21.06% | 14.31% |
| Demand mean pinball | 1.3798 | 0.9296 |
| Demand interval coverage | 77.28% | 83.53% |
| Demand mean interval width, units | 10.5897 | 10.1071 |
| Price MAE, USD | 5.3347 | 2.4802 |
| Price WAPE | 3.12% | 1.45% |
| Price mean pinball | 1.6347 | 1.3916 |
| Price interval coverage | 80.92% | 88.07% |
| Price mean interval width, USD | 16.7879 | 27.8452 |
| Cancellation weighted Brier | 0.0653823 | 0.0653657 |
| Cancellation weighted MAE | 2.4627 pp | 2.4434 pp |

All three HGB candidates won selection using their respective loss. Demand error decreased
about 32%; price MAE decreased about 54%. Price interval coverage is higher, but exceeds
the nominal 80% level while intervals are much wider than baseline. Widen-only calibration
cannot shrink these already over-covering price intervals. Demand raw coverage was 81.84%,
increasing to 83.53% after calibration; aggregate coverage does not guarantee each segment
covers 80%. Cancellation weighted Brier improvement is modest; no strong advantage claimed.
Metrics are for repetitive synthetic product/cutoff observations, not independent customer
records, and do not establish statistical significance or procurement profitability.
See evidence/phase_04_metrics.json for the full cohort, per-lead-and-type metrics, selection
scores and empirical corrections. No test feedback is used for model fitting or selection.

## Training-only walk-forward diagnostic
| Evaluation cutoff window (end exclusive) | Mature train rows | Mature evaluation rows | Seasonal median MAE | HGB median MAE |
|---|---:|---:|---:|---:|
| 2026-03-24 to 2026-05-08 | 289,800 | 15,876 | 4.2090 | 3.1140 |
| 2026-05-08 to 2026-06-22 | 318,150 | 15,876 | 4.2201 | 3.0924 |

These are two expanding-window demand-only diagnostics, distinct from final held-out test;
the 45-day window purges rows whose outcomes are unavailable by window end.

## Reproduce on Windows
Keep your Phase 1 and Phase 3 data and the existing virtual environment.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq train-forecasts --features data/processed/features-v1 --out data/models/forecast-v1
procure-iq verify-forecasts data/models/forecast-v1
procure-iq forecast-preview data/models/forecast-v1 --limit 2
Get-Content data/models/forecast-v1/metrics.json
```
Expected 100 automated tests (85 existing + 15 new), 3/3 hashed forecast output files,
44,226 held-out predictions for default world. IDs and metrics may differ slightly across
environments and dataset versions; consult actual local results. If output exists choose a new
directory. Artifacts are git-ignored; source, config, tests, docs and local evidence are tracked.

## Production-oriented practices and outstanding work
Train-only transformations, temporal validation, withheld test, physical prediction constraints,
explicit uncertainty, file provenance and integrity, fail-closed local artifact loading and
reproducible CPU training are implemented. Local test methods, config and compilation passed
and direct HTTP liveness returned 200 (planner_available false). Docker, hosted CI, Ruff and
pytest not run here; local unittest ran the suite. No lockfile; versions are captured in the
manifest and dependency ranges configured for Python 3.12. Model artifacts are executable
serialization; hashes are not an authenticity mechanism.

Real supplier/TBO data, true latent demand, paid prices, individual cancellation labels,
live inference, data/ML registry, drift monitoring, access control, further model comparisons
and business pilot verification remain pending. No assumption of independence between lead
checkpoints or cancellation exposures; repeated exposures are not unique units. No capital
allocation, ranking, portfolio simulation, CVaR or stop-loss enforcement yet.

## Next: Phase 5
Convert forecast outputs, supply terms and known constraints into transparent, ranked
procurement opportunities. The forecasts are not purchase instructions.
