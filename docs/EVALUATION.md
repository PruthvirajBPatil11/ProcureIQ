# Evaluation plan and measured baseline checkpoint
Phase 2 implemented no-prebuy, prior-year, buy-all-hot, random and separate hindsight greedy
baseline comparison on 365 service dates. See PHASE_02.md and BACKTEST_SPEC.md. Compare only
identical currency, market history, decision timing, assumptions and budget/constraints.
Report incremental contribution, ROI on cumulative spend, sell-through, unsold cost,
realized drawdown and reference gap. Hindsight greedy is not an exact oracle or upper bound.
No ML predictions yet: later forecast tests must compare walk-forward pinball loss, WAPE and
interval coverage. After optimization evaluate risk/profit, stress scenarios, ablations and
multiple seeds; no cherry-picked comparisons. Real data evaluation needed for a business pilot.

Phase 3 builds observed-only features with separated future labels and chronological splits,
purging cross-boundary label maturation. Train-only preprocessing/model selection and
walk-forward forecast evaluation still pending (see FEATURE_SPEC.md, PHASE_03.md).
