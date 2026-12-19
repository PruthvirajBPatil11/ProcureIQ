# Phase 11 — Decision intelligence and explainability

## Business question
A procurement analyst must understand what drove a forecast, why a candidate
passed or failed each screening rule, and how the draft allocation fits capital
and risk constraints. These are different questions and must not be conflated.

## Run locally (Windows)
Preserve the earlier generated data, .env, .git and .venv. Use your locally
generated and explicitly trusted Phase 4 model artifact only.

```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq build-explanations --trust-local-artifact
procure-iq verify-explanations --deep --trust-local-artifact
procure-iq explain-plan
procure-iq serve-live --weather-mode demo
```

Open http://127.0.0.1:8000, Opportunities and select a row. Decision gates and
central sensitivity are calculated for every verified ranking row. Saved model
attribution appears for the selected cohort. The initial selection is up to two
qualified, one economically rejected and one infeasible row per product type
at the first cutoff, where available. If a different cutoff or row is needed:

```powershell
procure-iq build-explanations --as-of 2026-09-29 --trust-local-artifact --replace
procure-iq build-explanations --row-id "f-08-07:2026-10-20:30" --trust-local-artifact --replace
procure-iq explain-opportunity --row-id "f-08-07:2026-10-20:30"
```

Use your own row IDs (from the ranking preview). Repeat --row-id for up to 32
unique rows. --replace replaces only the previous explanation JSON atomically;
it does not modify the ranking, plans, model or live feed. Use --out to keep a
different explanation file; the dashboard reads the canonical default file.
The explicit trust flag is required because joblib uses executable pickle; only
use artifacts you generated yourself. If the scikit-learn version does not
match, recreate the Phase 4 forecast in that environment and downstream
artifacts in their own new output paths; do not bypass the version check.

## What was implemented
1. Exact grouped interventional Shapley values for the **final** prediction
   pipeline (encoding, selected model, physical noncrossing bounds and calibration).
   No new SHAP dependency and no private estimator internals. The mathematical
   method is based on Shapley additive explanations; the standard Python shap
   package/TreeSHAP algorithm was not installed or used.
2. Gate-by-gate numeric evidence for feasibility and economics, using the
   immutable ranking manifest's policy, not whichever YAML is active today.
   The saved reasons control the displayed status because visible values may
   be rounded at the boundary. Infeasible economics are explicitly not evaluated.
3. Fixed-quantity central-case what-if analysis using the original financed
   cost, salvage and commission. Price +/-10%, addressable demand +/-20%,
   combined downside. These are illustrative shocks, not predictions,
   probabilities or new optimized positions.
4. Budget, modeled CVaR, active-position and existing city/supplier/route
   headroom with expected contribution minus modeled risk penalty. The
   allocation remains subject to solver status and human review. Not a proof
   that a particular constraint caused a choice or a shadow price certificate.
5. Offline explanation artifact, hash, source lineage, prediction and additivity
   verification; optional independent deep recomputation. API verification
   never executes pickle; missing attribution still allows gate explanations.
   No LLM, invented narrative, new live learning or purchase execution.

## Grouped Shapley methodology
The 56 approved inputs are partitioned into eight groups: market identity,
calendar and lead, inventory and bookings, search activity, market quotes,
announced events, prior-year comparison and trailing history. Grouping preserves
many within-group relationships (e.g. occupancy and capacity), makes the
explanation manageable, and reduces exponential computation to 2^8=256
coalitions. Four actual training references are selected deterministically by
SHA256 row ID order with the same product type and lead; service date must
precede validation. This is a deliberately small reference, not a statistically
representative global background. 256 x 4 = 1,024 hybrid input rows per explained
candidate. Evaluate the pipeline on all coalitions in a batch, average the four
predictions per coalition, then for each group i sum its marginal contributions
over all subsets S not containing i with weight 1/(8 * choose(7, |S|)).
Baseline + eight signed contributions = explained output. We explain net demand
P50 in units, market quote P50 in currency per unit, and cancellation share in
fraction (dashboard shows percentage points); quantile widths are displayed but
not attributed. 1e-8 absolute tolerance for additive identity and 1e-5 for
matching six-decimal saved predictions (tolerates output serialization).
Maximum 32 rows per artifact controls CPU, file size and response size.
Reference: https://shap.readthedocs.io/en/latest/example_notebooks/overviews/An%20introduction%20to%20explainable%20AI%20with%20Shapley%20values.html

Interventional hybrids can violate relationships between groups; attribution
describes the model relative to a chosen background, not causal impact or an
individual feature's intrinsic importance. No claims of global feature importance
from the small deliberately selected cohort. Live PredictHQ/Open-Meteo data remain
in a separate review feed; historical event features are simulated and available
only at the recorded cutoff. No post-cutoff outcome labels enter attribution
computation; feature artifact verification hashes existing label files but does
not consume their outcome values.

## Results and limits
See docs/evidence/phase_11_* for local full-history source receipts and tests.
Shapley artifact is generated from the user's local source IDs, not distributed
with code. The API reads, verifies and explains only verified ranking and
playbook results; source changes invalidate cached verification. Self-hashes are
integrity checks, not signatures; independent deep verification reconstructs
the explanations from the trusted model and input files. A reference cohort
or model change can change values. No causal validation, global representativeness,
real negotiated contract validation, public authentication, production load
testing or hosted deployment in this phase. Windows validation and full visual
browser QA remain pending. Automatic provider polling from Phase 10.1 remains
unchanged.
