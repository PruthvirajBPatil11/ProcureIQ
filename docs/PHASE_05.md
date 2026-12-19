# Phase 5 — explainable procurement opportunity ranking

## Implemented
- Strict observation/forecast/contract validation with source lineage, cohort coverage and
  timestamp checks; no label/oracle parsing or joblib deserialization during scoring.
- Minimum-lot prepaid candidate economics using the Phase 2 capital, salvage, commission
  and addressable-demand assumptions. Quote/demand forecast endpoints and medians are used
  in a configurable nine-point scenario grid with independent weights.
- Calculate expected incremental contribution, ROI, sell-through, break-even sell-through,
  expected downside loss, worst grid state, loss-weight proxy and risk-adjusted ROI.
- Apply configured minimum lot, remaining capacity, pointwise budget/city cap, horizon,
  materiality, cancellation, downside and return gates. Keep all rejected candidates and reasons.
- Rank only inside independent decision-time snapshots; publish audit CSV, per-snapshot
  summary and checksummed manifest. Preserve observed supplier, city, plan/route/departure,
  remaining capacity, bookings/searches, known event count and available prior-year pace.
- Separate post-publication synthetic outcome evaluation. No future target enters ranking.
- All earlier source, tests, docs and commands preserved. No new dependencies.

## Measured full local run (synthetic; balanced risk)
| Quantity | Result |
|---|---:|
| Held-out candidate rows | 44,226 |
| Hotel candidate rows | 31,590 |
| Flight candidate rows | 12,636 |
| Qualified for review | 15,709 |
| Qualified hotel rows | 9,222 |
| Qualified flight rows | 6,487 |
| Screened out | 28,517 |
| Feasible but rejected | 21,484 |
| Physically infeasible / no minimum-lot economics | 7,033 |
| Decision snapshots | 87 |
| Snapshots with a review candidate | 76 |
| Output data files verified | 2/2 |
| Unittest methods | 126 (100 existing + 26 new) |

Cutoffs 2026-09-20 through 2026-12-15 UTC, five positive lead checkpoints
(3,7,14,30,45 days) where held-out labels are available within history. Candidate rows can
refer to the same product/service date at different cutoffs. They cannot be summed as
purchase opportunities or commitments. 35.52% passed all configured screening gates.
Manifest gives overlapping reason counts: insufficient capacity 7,033; minimum median
sell-through not met 21,483; loss-weight limit failed 20,239; contribution hurdle failed
20,488; ROI hurdle failed 20,900; risk-adjusted ROI failed 21,073. These counts overlap.
All cancellation-share predictions met the 20% screen in this world; the rule is exercised
in unit tests.

## Isolated minimum-lot synthetic outcome audit
The evaluation joins post-decision proxy labels only after ranks have been written. No
parameter is tuned on these results. Per-row mean contribution below is USD after
commission opportunity cost and financing, not realized commercial or portfolio profit.

| Cohort / fixed heuristic | Rows | Mean realized incremental contribution per evaluated row | Positive fraction |
|---|---:|---:|---:|
| Qualified, isolated minimum lots | 15,709 | 527.16 | 97.85% |
| Feasible but rejected, isolated minimum lots | 21,484 | -437.73 | 15.92% |
| Top risk-adjusted rank per qualified cutoff | 76 | 871.94 | 100% |
| Current-quote margin-only top rank on same cutoffs | 76 | -719.32 | 0% |
| Median-forecast ROI-only top rank on same cutoffs | 76 | 886.09 | 100% |

The current-quote-only comparator ignores demand and illustrates the danger of buying
solely for a quoted margin; it is intentionally simple, not the Phase 2 portfolio policies.
The median-forecast ROI-only additional diagnostic uses the same forecasts without grid risk
gates and has higher average contribution than our risk-adjusted top rank. There is no
demonstrated return or loss-rate advantage over that stronger comparator here. Both top-one
sets had zero losing rows in these 76 synthetic cutoffs; that is not a loss guarantee.
The risk-adjusted approach remains useful for explicit uncertainty/materiality review.
Qualified mean grid loss weight 1.638% vs observed negative contribution fraction 2.145%;
feasible rejected mean loss weight 89.134% vs negative fraction 84.077%. The illustrated grid
loss weights are **not** estimated probabilities; calibration and dependence remain needed.
Qualified prediction MAE of incremental contribution: $75.62. Top risk-adjusted
prediction MAE $31.14 vs median comparator's $38.92 (same grid forecasts evaluated for the chosen
rows). All results are single-seed, synthetic, repeated and not statistically independent;
no portfolio totals, drawdown, actual capital use or inference about TBO business performance.

## Risk-profile sensitivity
The unchanged forecast data with conservative settings (risk aversion 2.0 rather than 1.0)
produced 15,703 qualified and 28,523 rejected rows, compared with balanced 15,709 and 28,517.
Per-candidate economics are unchanged while downside-weighted scores differ and six more rows
are screened out. Effect is modest in this dataset. Stop-loss is configured but unenforced
until Phase 6; city/budget checks here are only pointwise. No optimized quantities or
joint-dependence scenario portfolio is claimed.

## Reproduce on Windows
Keep Phase 1/3/4 generated artifacts; source code is cumulative.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq rank-opportunities
procure-iq verify-ranking data/processed/opportunities/ranking-v1
procure-iq ranking-preview data/processed/opportunities/ranking-v1 --limit 3
procure-iq evaluate-ranking
```
Optionally compare a conservative profile:
```powershell
procure-iq rank-opportunities --risk-profile configs/risk_profiles/conservative.yaml --out data/processed/opportunities/ranking-conservative-v1
procure-iq verify-ranking data/processed/opportunities/ranking-conservative-v1
```
Each command uses the user's installed local artifacts with matching manifest identities.
Ranking and evaluation outputs must not exist; use a different --out path for reruns.
Windows counts are expected to agree if Phase 4 predictions and configs match, but
fingerprints differ with source lineage. See OPPORTUNITY_SPEC.md for formula and schemas;
docs/evidence/phase_05_* for local observed run, verification, preview, evaluation,
risk-profile comparison, HTTP liveness and tests.

## Production-oriented choices and gaps
Typed validated inputs, explicit economic assumptions, deterministic scoring, fail-closed
lineage checks, Decimal accounting, atomic publication, output reconciliation, separate
evaluation and comprehensive tests are useful production engineering practices.
Phase 5 adds no new dependency. Local unittest, config, compile and direct HTTP liveness
tests executed. Hosted CI, Ruff, pytest and Docker were not executed by this local host.
Real supplier/TBO data, actual market share/prices, fees/refunds, API authorization,
time-versioned terms, independent evaluation seeds and operational risk governance remain pending.
Future work: Phase 6 scenario generation/optimization with shared budget, minimum-lot
activation, capacity/concentration constraints, risk limits and budget sweeps. No real
inventory transaction is executed; this phase is an offline simulated review system.
