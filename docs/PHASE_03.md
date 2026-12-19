# Phase 3 — feature engineering and model-ready data

## Implemented
- Cutoff-safe feature engine using observable market prefixes, calendar/lead-time, pace,
  searches, scarcity, quotes, known events, completed comparable prior-year history and
  trailing 7/28-day completed outcome rollups. Exact model-column allowlist in the manifest.
- Per-service-date and positive lead checkpoint grain, daily market grouping validation and
  explicit missing values with history/interval availability flags and counts.
- Separate target builder for observable future accepted/net-confirmed demand, aggregate
  cancellation share, quote proxies and sold-out outcomes. Oracle demand is not a feature or target.
- Purged chronological train/validation/test assignments based on cutoff and target maturity.
- Deterministic gzip CSV pair, manifest with file hashes, input/target schemas, counts and
  missing-value/range diagnostics. Deep verifier scans feature/label identity and split alignment.

## Measured output (local, synthetic)
| Item | Result |
|---|---:|
| Source market product/service-date groups | 91,980 |
| Paired feature/label rows | 459,900 |
| Input columns (numeric/boolean 52, categorical 4) | 56 |
| Target columns | 9 |
| Hotel feature rows | 328,500 |
| Flight feature rows | 131,400 |
| Train rows | 346,500 |
| Validation rows | 44,226 |
| Test rows | 44,226 |
| Purged boundary-crossing rows | 24,948 |
| Comparable prior-year inputs available | 230,580 |
| Known-event feature rows | 3,834 |
| Compressed feature + label file bytes | 45,789,941 |
| Full row alignment / temporal split audit | 459,900 verified |
| Dataset output file integrity | 2/2 verified |
| Automated unit/integration/golden test methods | 85 passed (67 existing + 18 new) |
| HTTP liveness | 200, phase 3, planner unavailable |

Validation cutoff starts 2026-06-22 UTC; test cutoff starts 2026-09-20 UTC; source ends
2026-12-19 exclusive. All dates are synthetic. Row counts are not individual bookings.
Purged rows remain in artifacts for audit but must not be used to fit/evaluate models.
The test confirms future completed history and unannounced events cannot enter past features;
changing the outcome suffix does not change features at the same cutoff.
Full artifact generated once; repeated small fixture produces identical bytes. File hashes
and full deep verification are recorded in docs/evidence. No model training or accuracy report.

## Rationale and constraints
This typed feature contract and availability timestamps provide a reusable boundary for training,
offline backtests and future production serving. Real source mappings, live feature store,
inference pipeline, imputers/encoders fitted only on train and model versioning remain pending.
The features and targets are synthetic quote/accepted demand proxies, not market forecasts,
true uncensored demand, actual cancellation probabilities or booked-price cash records.
No real event confidence or live weather/FX/search data is available; modeled event strengths
are assumptions, not measured effects. Raw per-checkpoint search ratios can vary even above one
due to independently sampled proxy searches; no customer-level conversion identity is assumed.
Docker, hosted CI, pytest and Ruff not executed in this host; unittest and HTTP verified.

## Next phase
Train demand distribution, price, and cancellation models using only the approved input
columns, train-only preprocessing, validation for selection, final held-out test evaluation,
and walk-forward experiments. Report actual measured performance against simple baselines.
