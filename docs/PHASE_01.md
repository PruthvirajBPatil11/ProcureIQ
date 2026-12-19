# Phase 1 — Data engineering and travel-market Digital Twin

## Implementation and tools
- NumPy seeded Poisson/binomial draws; explicit YAML pricing, seasonality, cancellation and event
  assumptions. Market observations/private oracle kept separate.
- Pydantic typed catalog, booking/cohort, market observation, supplier contract and event models.
- Standard library CSV/gzip, SHA-256, atomic publication, SQLite-ordered chronological replay.
- Local Hotel Booking Demand and EaseMyTrip benchmark CSV adapters; hashed calibration records.
- Source registry backed by validated market-file adapter, reusable by backtesting/forecasting.
- Reproducible synthetic catalogue across 15 cities, 45 hotels with 2 independent rate-plan
  inventory buckets each, 12 directed routes with 3 daily departure slots each.
- New cross-platform .gitattributes; all generated/raw data remain git-ignored.

## Actual local verification
| Metric | Result |
|---|---:|
| Full history service days (2024-12-19 to 2026-12-18 inclusive) | 730 |
| Catalog products (hotel 90, flight 36) | 126 |
| Synthetic event announcements | 35 |
| Product/service-date records | 91,980 |
| Observable market checkpoints | 551,880 |
| Hotel observations | 394,200 |
| Flight observations | 157,680 |
| Booking/cancellation cohort events | 1,373,235 |
| Accepted booked units | 5,334,246 |
| Cancelled units | 532,197 |
| Final confirmed units (sum across service dates) | 4,802,049 |
| Sold-out checkpoints | 24,041 |
| Oracle-only rejected units | 99,354 |
| Dataset file integrity | 6/6 verified |
| Compressed data file sizes | 23,716,249 bytes |
| Unit/integration/golden test methods | 47 passed (25 existing, 22 new) |
| HTTP liveness | 200, planner unavailable |

The booking cohort records are not individual customer bookings. All counts refer to generated
synthetic data, not historical TBO performance. Integrity: accepted - cancelled = final confirmed.
Manifest and raw test/CLI output are under docs/evidence. Tests include an announcement leakage
check and deterministic compressed bytes on a small repeated world. A full-world repeat was not
executed; library versions can affect reproducibility.

## Source verification and open limitations
The original hotel research article and flight dataset listing were identified. The actual
benchmark CSVs and dataset-specific terms have not been acquired/verified. Users may supply licensed
files; fixture tests do not constitute empirical data calibration. Default generation uses
synthetic assumptions only, with a fixed as-of date and provisional USD. The simulator uses
simplified cohort timing, current quote (not ledger price), independent rate-plan capacity,
and fixed lead-time checkpoints. Event catalogue is hypothetical. No models or decisions yet.
Parquet/DuckDB and real streaming transport are pending; gzip CSV supports portable Phase 1.
Build and hosted CI, Ruff and pytest have not been run in this environment; unittest and live API passed.

## Next phase
Use market observations only to construct walk-forward policies and the backtest harness.
Oracle outcomes available exclusively for validation/regret and simulator environment settlement.
Dedicated business/settlement assumptions, not checkpoint quote, must define realized profit.
