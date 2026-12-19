# Explanation contract
Canonical artifact: data/processed/explanations/explanations-v1.json.
Source IDs: ranking_id, forecast_id, feature_set_id; explanation_id is SHA256
of canonical JSON excluding explanation_id. Eight fixed groups and 1..32 unique
held-out rows, each with four reference IDs; three finite outputs, each with
baseline, prediction, eight signed contributions. Check source identities,
prediction match within 1e-5 (absolute), additivity within 1e-8 (absolute),
group coverage and no execution authorization. CLI deep verification repeats
the exact calculation against verified source artifacts and compares the
recomputed fingerprint. No joblib load in API. Nondeep verification does not
prove mathematically forged but rehashed attributions correspond to the model.
Local trusted files only.

GET /api/v1/explanations/opportunity?row_id=...
Returns row identity/currency/ranking ID, recorded qualification/rank/reasons,
ten gates (actual/threshold/operator/status/unit), up to six central-case
sensitivities, attribution status and optional stored attribution. Missing
ranking/row → 404; corrupted or mismatched explanation artifact → 409;
valid ranking with absent or unselected explanation row → not_generated.
No source model execution, simulated trade, provider request or reoptimization
on GET. Rank ordering: risk-adjusted ROI descending, expected incremental
profit descending, stable row ID tie-break.

GET /api/v1/plans/{run_id} and POST /api/v1/plans include additional
explanation: plan_id, objective, expected_profit, risk_penalty, used/limit/headroom
for budget, modeled CVaR, active positions and exposures. Scope is one saved
portfolio. Values reconcile with the verified playbook; unused limits do not
imply a better plan exists. Greedy comparator and item review drivers remain
in the existing plan. No counterfactual optimizer causal attribution.

Sensitivity scenarios use central addressable units * demand factor (floor),
central adjusted sale quote * price factor (cents), fixed lot and financed unit
cost, salvage and commission. No quantity sensitivity for infeasible lot.
Profit = sold units * adjusted quote + unsold units * salvage - financed cost
* lot - sold units * rounded per-unit commission. The sensitivity central case
is not expected scenario-weighted incremental profit.
