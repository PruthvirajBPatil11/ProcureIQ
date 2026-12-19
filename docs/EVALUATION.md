# Evaluation plan and measured baseline checkpoint
Phase 2 implemented no-prebuy, prior-year, buy-all-hot, random and separate hindsight greedy
baseline comparison on 365 service dates. See PHASE_02.md and BACKTEST_SPEC.md. Compare only
identical currency, market history, decision timing, assumptions and budget/constraints.
Report incremental contribution, ROI on cumulative spend, sell-through, unsold cost,
realized drawdown and reference gap. Hindsight greedy is not an exact oracle or upper bound.
Phase 4 compares quantile pinball loss, WAPE, interval coverage and weighted cancellation Brier,
with a held-out temporal test and two training-only expanding-window median diagnostics. After optimization evaluate risk/profit, stress scenarios, ablations and
multiple seeds; no cherry-picked comparisons. Real data evaluation needed for a business pilot.

Phase 3 builds observed-only features with separated future labels and chronological splits,
purging cross-boundary label maturation. See FEATURE_SPEC.md and PHASE_03.md for the feature data contract.
See PHASE_04.md and evidence/phase_04_metrics.json for measured forecast results; all synthetic.
