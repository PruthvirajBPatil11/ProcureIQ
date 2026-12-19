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

Phase 5 locks the ranking before joining test labels for isolated minimum-lot outcome diagnostics.
Compare qualified vs feasible rejected and top-1 paired snapshots vs fixed current-quote margin
and median-forecast ROI heuristics on the same cutoffs. Do not add profits across repeated product
dates/lead times or claim portfolio performance. See PHASE_05.md and phase_05_evaluation.json.

Phase 6 compares a locked single-cutoff MILP allocation vs constrained standalone ROI greedy.
See PHASE_06.md, OPTIMIZER_SPEC.md, evidence/phase_06_* for exact reported expected and proxy
outcome metrics, shared constraints, budget saturation and a smaller capital sweep. Unit tests
compare against exhaustive enumeration and exercise binding CVaR; default synthetic snapshot
has zero modeled loss in all nine regimes. No rolling backtest or actual capital claim.

Phase 7 does not tune or evaluate a new predictive model. It checks faithful conversion of
three verified Phase 6 plans (balanced $1m, balanced $5k, conservative $1m), and tests
negative/empty cases, date boundaries and semantic reconciliation including tamper rejection.
See PHASE_07.md and evidence/phase_07_* for measured outputs. No live outcome evaluation.

Phase 8 uses the held-out chronological ranking across 87 available decision cutoffs, with
run-off through final label maturity. Every acquisition is unique per product/service-date;
no summing repeated checkpoint counterfactuals. Compare realized incremental contribution
against the zero no-prebuy reference; also compare distinct portfolio-policy runs at the same
starting budget. Stress overlay is deliberate scenario analysis, not a fitted probability or
actual trade performance. Review the worst drawdown, capital usage, freeze day and
post-freeze purchase count as well as profit. See PHASE_08.md and evidence/phase_08_*.

Phase 9 evaluates integration rather than model accuracy: 198 cumulative local unittest
methods, runtime API checks against the full existing synthetic artifacts, actual new
$5k plan & verified PDF, restart persistence, source tamper rejection, bounded validation,
and semantic reconstruction of all four saved replay variants. DOM-logic smoke uses
captured actual API payloads, not a browser rendering test. Timings are one local sample,
not load/latency guarantees. See PHASE_09.md and evidence/phase_09_*.

Phase 10 evaluates event visibility and exact join integrity, not prediction accuracy
or causal impact. Every ranking row's synthetic known_event_count independently
reconciles. Full synthetic scan: 87 cutoffs, 44,226 rows, 4 distinct visible events,
136 event-cutoff signals, 432 affected-at-cutoff rows, 73 qualified overlaps.
Operator import demo tests late first-seen timestamp and unchanged synthetic records.
See PHASE_10.md and evidence/phase_10_*.

Phase 10.1 checks live provider contract and retrieval integrity, not forecast skill.
15/15 actual weather markets, 105 latest daily records, 112 observation history
including repeat; authenticated PredictHQ missing token explicitly skipped. Controlled
provider fixtures test duplicate, paging, malformed records, retry, credentials and
staleness. No event impact fit or real commercial outcome.

## Phase 11 explanation fidelity
Seven selected held-out rows x three central outputs reproduced the saved
forecasts within 1e-5 and additive identity within 1e-8. Independent model
recomputation matched the explanation artifact ID exactly locally. Gate and
sensitivity scope audit covered all 44,226 ranking rows (37,193 feasible
minimum lots, 7,033 infeasible). This tests computational fidelity and policy
traceability, not causal interpretation, business utility, or incremental
forecast accuracy. No test labels were used to fit new models.
