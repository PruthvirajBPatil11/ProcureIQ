# Phase 6 — scenario MILP, static stop-loss and budget sweep

## Delivered
- Verified ranking snapshot adapter, full budget/profile re-screening, integer quantity options,
  shared capital, city, supplier and route exposure, active position limit.
- Nine correlated-across-position demand/price regimes representing 2,000 weighted scenario
  instances; exact scenario accounting and CVaR cap on nonnegative incremental portfolio loss.
- SciPy/HiGHS MILP, feasible greedy comparator, explicit time-limit/fallback status,
  cent-level Decimal verification, standalone newsvendor benchmark and acquisition price ceilings.
- Seven-budget sweep and finite-difference marginal expected contribution; JSON/CSV results with
  source lineage and verified atomic publication. Separate proxy evaluation after plans are locked.
- Cumulative source and tests, configs, ADR, and evidence.

## Measured local Phase 5 full-world snapshot (2026-09-20 UTC)
630 candidate rows, 282 qualified minimum lots and 1,965 quantity choices after size-level
screening. All plans below use the same source forecast and cutoff. Default USD 1 million,
balanced, 10-position cap. Solver achieved configured gap target (reported gap 0).
| Metric | MILP | Constrained ROI greedy |
|---|---:|---:|
| Positions | 10 | 10 |
| Units | 260 | 100 |
| Committed capital | $22,373.00 | $8,675.90 |
| Mean modeled incremental contribution | $19,261.34 | $8,137.96 |
| Minimum modeled regime contribution | $12,329.14 | $7,320.50 |
| Modeled CVaR loss | $0 | $0 |
| Configured stop-loss target | $100,000 | $100,000 |

All ten selected positions are flights at this cutoff. Capital utilization is 2.24%; the ten-position
limit and qualified demand sizes bind before the large budget. No forced spending.
Illustrative example f-00-13: 26 units, $85.00 unit acquisition, $86.05 effective cost,
$150.13 standalone acquisition ceiling. See phase_06_preview.json for exact position rows.
The greedy selection uses only 100 units and is weaker on absolute contribution under a position
limit; it also uses less capital. Do not claim a relative real return advantage.

## Budget sweep
Full 0.25x–3x ($250k–$3m) base-budget sweep: all seven alternatives have the same expected profit
and capital, because the same ten positions and quantity hurdles dominate the loose capital limit.
This is a meaningful saturation finding. A smaller illustrative base budget ($10,000) demonstrates
capital/concentration constraints and both product types without modifying the data.
| Budget | Committed | Positions | Mean modeled contribution | Product mix |
|---:|---:|---:|---:|---|
| $2,500 | $2,486.34 | 5 | $1,741.32 | hotels |
| $5,000 | $4,990.98 | 6 | $4,617.39 | hotels + flights |
| $7,500 | $7,499.56 | 6 | $7,053.14 | flights |
| $10,000 | $9,995.01 | 8 | $9,390.98 | flights |
| $15,000 | $14,985.91 | 10 | $14,032.36 | flights |
| $20,000 | $19,963.60 | 10 | $17,832.93 | flights |
| $30,000 | $22,373.00 | 10 | $19,261.34 | flights |

All seven meet the gap target and modeled CVaR cap; there is no modeled portfolio loss on
these regimes. In the default conservative profile the target drops from $100k to $50k and
lambda rises from 1 to 2, but the allocation and modeled contribution remain unchanged because
the modeled loss is zero. A $2,500 conservative run also yielded the same allocation as balanced.
Unit tests on a deliberately risky fixture demonstrate that stricter risk settings can prevent
a risky choice; do not claim that changing profiles always changes a plan when the limit is slack.

## Independent single-cutoff proxy outcome check (after plans frozen)
Phase 3 held-out observed proxy labels: purchased 260 optimized units, sold 248 (95.38%),
incremental proxy contribution $18,346.50 vs predicted $19,261.34; greedy bought and sold 100,
proxy contribution $8,039.50 vs predicted $8,137.96. These are single-cutoff synthetic
counterfactual results, not transactions. The forecast absolute error is larger for the larger
optimized portfolio. No portfolio performance across dates or stop-loss breach statistics.

## Run on Windows
Keep the Phase 5 ranking artifact and the earlier generated data. Do not regenerate/retrain.
```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq optimize-portfolio
procure-iq verify-plan data/processed/plans/plan-v1
procure-iq plan-preview data/processed/plans/plan-v1
procure-iq evaluate-plan
procure-iq budget-sweep
procure-iq verify-plan data/processed/plans/sweep-v1
procure-iq budget-sweep --budget 10000 --out data/processed/plans/sweep-low-v1
procure-iq verify-plan data/processed/plans/sweep-low-v1
Get-Content data/processed/plans/sweep-low-v1/budget_summary.csv
procure-iq optimize-portfolio --risk-profile configs/risk_profiles/conservative.yaml --out data/processed/plans/plan-conservative-v1
```
Example alternate cutoff: `procure-iq optimize-portfolio --as-of 2026-10-01 --budget 10000 --out data/processed/plans/oct-v1`.
All outputs immutable; choose new --out if rerunning. Solver uses 30s max per solve. Use
`procure-iq plan-preview data/processed/plans/sweep-low-v1 --budget 5000` for the mixed allocation.
No actual purchase approval. Implementation/evaluation technical details in OPTIMIZER_SPEC.md;
raw observed evidence in docs/evidence/phase_06_*.

## Production-oriented contributions and remaining work
Explicit solver dependency and sparse formulation, fail-closed validated boundaries,
single-cutoff lineage, bounded runtime, feasible fallback, exact Decimal audit, atomic reports,
testable constraints and independent evaluation. CVaR uses assumed common regimes and fixed
weights, not an estimated joint distribution; validated only on synthetic inputs. Price ceiling
is an indicative economic threshold subject to portfolio re-optimization. No actual API
planner readiness, execution authorization, supplier data, real contractual terms, rolling
inventory/cumulative stop-loss, real-world performance, or deployed production service yet.
Phase 7 creates the structured approval-oriented playbook; Phase 8 implements chronological replay.

Local verification: 154 unittest methods (126 earlier + 28 additional) passed, including
Phase 0's three golden profile subtests, full plan/sweep verification, separate proxy evaluation,
config validation, compileall and direct HTTP liveness. pytest/Ruff, Docker and hosted CI
were not executed in the local host (pytest and Ruff unavailable); run Windows pytest before push.
