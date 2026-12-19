# Model choice ledger

Phase 4 evaluates simple train-fitted models before selecting a learned model. The three tasks
are observable remaining confirmed demand proxy, conditional future weighted market quote,
and exposure-weighted aggregate cancellation share.

| Candidate | Role | Why |
|---|---|---|
| Seasonal prior-year with grouped fallback | Demand baseline | Cheap, explainable, tolerates unavailable comparison |
| Event-adjusted seasonal | Demand competitor | Tests value of announced event multipliers |
| Current quote + empirical residuals | Price baseline | Existing quote is known and inexpensive |
| Grouped exposure-weighted rate | Cancellation baseline | Simple type/lead aggregate |
| Histogram gradient boosting | All three tasks | Nonlinear interactions, native missing values/categoricals, quantile loss for demand/price |
| LightGBM/XGBoost | Not executed | Alternatives, not installed in local runtime |
| Hierarchical / foundation models | Deferred | Need evidence of benefit, more data and compute |

Scikit-learn HGB selected for all three tasks using only the selection cohort. See
evidence/phase_04_metrics.json for every candidate's selection metrics and the held-out results.
Separate calibration applies only to the chosen quantile models. Price bounds over-cover the
80% target; cancellation improvement is small. Neither demonstrates real-world commercial lift.

Optimization candidates: greedy, newsvendor and scenario MILP/CVaR. No winner selected.

Phase 11 adds model-agnostic grouped interventional Shapley values over final
net demand P50, market quote P50 and cancellation share. No third-party shap
package: exact enumeration of eight semantic groups using four matched training
rows and the public forecast bundle. See PHASE_11.md for parameter rationale.
