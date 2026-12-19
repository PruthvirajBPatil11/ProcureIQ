# Phase 2 — Historical backtesting and baseline policies

## Implemented
- Verified Phase 1 market dataset loader; grouped contiguous product/service-date snapshots.
- Walk-forward historical candidate construction at a fixed T-14 checkpoint with a completed
  comparable service date 364 days earlier. The 365-day test window retains preceding history.
- Strict separation of immutable decision-time records from post-decision settlement outcomes.
- Five policies: no pre-buy, last-year-same, buy-all-hot, seeded random and a separate
  clairvoyant greedy hindsight reference. Only the explicitly labeled reference receives outcomes.
- Shared revolving effective capital, city concentration, min-lot/available capacity and active
  position caps, including overlapping holdings. No stop-loss enforcement or optimizer yet.
- Explicit synthetic settlement accounting with forgone commission and financing; capital
  released on settlement before same-day new purchases.
- Daily realized P&L, drawdown, sell-through, cumulative acquisition cost, incremental ROI,
  portfolio commitments and signed gap to the hindsight reference.
- Deterministic CSV/JSON result publication and SHA-256 verification; trade audit rows with
  decision timestamp, available prior history timestamp, quote, constraints, reason and outcome.

## Measured results
Data: Phase 1 synthetic world, 730 service dates; evaluation 2025-12-19 through 2026-12-18,
365 service dates, 45,990 candidate product/service-date pairs; USD provisional budget
1,000,000; 10 concurrent-position cap. One seed and one settlement assumption configuration.

All five policies use the same USD 5,407,421.71 modeled baseline commission on addressable
post-decision demand. Incremental profit is additional contribution after subtracting forgone
commission, acquisition and financing costs. It is not gross platform revenue or actual TBO P&L.

| Policy | Incremental profit (USD) | Sell-through | Max realized daily-equity drawdown (USD) |
|---|---:|---:|---:|
| No pre-buy | 0.00 | n/a | 0.00 |
| Last-year-same | 172,776.97 | 83.45% | 0.00 |
| Buy-all-hot | -255,145.01 | 25.17% | 255,145.01 |
| Random | -275,603.40 | 29.32% | 275,603.40 |
| Hindsight greedy (evaluation only) | 294,121.12 | 100.00% | 0.00 |

Last-year-same has 18 losing individual positions, despite no decline in the daily aggregate
realized equity curve, so zero daily drawdown does not mean it is risk-free. The active-position
cap was binding for all purchase policies; peak committed capital was below 3.2% of budget.
The hot/random baselines exceed the configured USD 100,000 loss policy target in realized
drawdown. Stop-loss/CVaR enforcement is a Phase 6 and Phase 8 deliverable, not present here.
These results are not evidence of real-world predictive accuracy or a recommendation.

## Validation
- 67 automated unittest methods passed (47 prior + 20 new); source compilation passed.
- Full 365-day backtest completed; 3/3 report files verified; output run manifest and summary
  preserved under docs/evidence. Small authored golden arithmetic and repeated fixture tests.
- Actual local HTTP 200, Phase 2 and planner_available=false.
- No actual TBO data, booked prices or supplier terms; not fit for live capital decisions.
- Docker, hosted CI, Ruff and pytest not available in execution host; unittest ran instead.
  User must run pytest on Windows and verify the CLI before committing.

## Next phase
Derive point-in-time features and test leakage; forecasting later must compare against simple
forecast benchmarks and report calibration. Optimizer later must beat measured decision
benchmarks under comparable risk and assumptions, not cherry-pick against the worst policy.
