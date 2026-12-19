# Limitations after Phase 10
Default world and labels are synthetic only; actual benchmark files and TBO schema/data pending.
Feature inputs use synthetic event multipliers and noisy search counts; no source confidence
probability, true latent demand, external live weather, FX or production features. Targets are
censored accepted demand / quote / aggregate cancellation proxies, not true demand, paid
price or customer-level cancellation probabilities. Missing historical features remain null.
Phase 4 fits models on synthetic history, with fixed chronological validation/test and two
training-only walk-forward median diagnostics. Coverage is empirical, not a guarantee under
drift. P10/P90 after calibration are widened bounds rather than exact marginal quantiles.
Phase 5 uses fixed illustrative independent quantile grid weights, not calibrated loss probabilities.
Economic materiality is not statistical significance. Ranking only screens minimum lots
within individual cutoffs, not shared-budget allocations. Terms are static synthetic assumptions.
Independent outcome evaluation is a correlated minimum-lot counterfactual, not commercial returns.
Phase 6 implements an offline single-cutoff scenario MILP, modeled CVaR cap, quantity selection,
budget sweep and standalone price ceilings. Uses nine common market regimes with illustrative
weights, no calibrated joint scenario dependence. Phase 6 alone has no rolling holdings or live stop-loss; no authenticated API, full UI or production deployment. Single-cutoff proxy outcomes are not trades;
unused budget can be appropriate and risk profiles need not change a result when the constraint is slack.
Phase 2 economics remain simplified single-seed counterfactuals. Docker and hosted CI unverified
locally. Do not use these results for real capital decisions.

Phase 7 interprets a frozen synthetic allocation; no new model or solver execution. Reported
buy-by and checkpoint dates are illustrative UTC review policy relative to the historical
cutoff, not actual supplier expiration times; actual service timezone, terms and authority must
be confirmed. Standalone ceiling does not preserve portfolio feasibility at changed prices.
Review triggers are proposed only, not evaluated live. Alternative allotment/top-up requests
are unpriced and not verified or additive. Scenario sell-through and loss weights are not
calibrated probabilities. SHA-256 provides integrity checks relative to the manifest, not a
signature or authentication. JSON and CSV are deep-reconciled, PDF checked by hash and
basic format, not independently semantically attested. No trading, orders or production approval.

Phase 8 implements historical daily replay, not a live supplier connection or a transactional
broker. Forecast checkpoints can be stale; age is explicitly logged, and future weighted
quotes approximate all held-inventory sales. Outcomes are censored market demand proxies,
not additional demand created by acquisition and not actual booking or cancellation receipts.
The shared capital book is a simplified virtual ledger: financing is prepaid/reserved,
settlement at service UTC midnight releases cost and credits sale/salvage proceeds;
commission forgone is a separate opportunity cost. Rolling capital and concentration caps
remain relative to original budget; profits can replenish cash but do not raise the caps.
A simulated stop-loss freeze is irrevocable within each run and blocks new commitments only.
Mark CVaR uses fixed illustrative common regimes with realized net incremental profit offset.
It may rise after purchase; losses can exceed the cap, especially under the non-releasable
pre-buy contract. No early liquidation is invented. Sales checkpoint reviews use observed
net market bookings as an indicative proxy, not sales from the held inventory. Stress
multipliers are an illustrative overlay after a declared onset on modeled demand/price
and service-date settlement proxies, not a regenerated market or causal event model.
Replay verification reconciles the saved decision journal without rerunning the solver;
does not prove global optimality or external provenance. No orders, real time feed, real
PnL, real stop-loss guarantee, automated approval or deployment claimed.

Phase 9 is a local single-process application for trusted local data and a historical
synthetic demonstration. No authentication, RBAC, tenant isolation, database, external
feed, TLS termination, public hosting, or authorization to buy. Keep it bound to loopback;
do not publish the service. Host/origin checking, bounded JSON and local path checks are
defense-in-depth, not identity or a secure sandbox. Successful artifact verification is
cached by local file metadata; it detects ordinary modifications but is not a cryptographic
signature or defense against concurrent adversarial filesystem changes. Never expose
untrusted files or modify source artifacts during a solve. Plan creation is synchronous,
one active solve per process, with a limit of 20 generated runs and manual archiving.
Cold replay verification takes time; no latency SLA, load test, or hosted CI/Docker
validation. The dashboard does not depend on Node or a CDN; Swagger UI can need its
default remote assets. A JS DOM-logic smoke test with actual API responses passed, but
interactive rendering/visual QA was unavailable (Chromium binary missing locally).

Phase 10 shows only events visible at exact historical ranking cutoffs. It uses existing
destination city and service date; no origin/routing effect, event attendance or causal
lift is estimated. Scenario multipliers were already used in features; no reapplication.
Operator notices are bounded local assertions with unverified URLs and timestamps;
no source fetch, immutable ingestion ledger, revision/retraction or authentication.
Overlapping event counts are deduplicated by row at cutoff but same product/date may
recur across cutoffs. No event confidence score, live event alert subscriptions or
new forecast for future current dates. No changes to allocation/risk enforcement.

Phase 10.1 actual live weather fetched in non-commercial mode; paid event token not
provided, authenticated event connection unverified. Provider dates and relevance
are assertions, not independent confirmations. Radial scope is not validated
impact radius; no fuzzy dedup, causal lift calibration or weather outage proof.
Local append-only application SQLite not immutable/signature-backed; retention,
quota budgeting, managed scheduler, source SLA/authentication, and pilot terms
remain work. No live output enters the historical forecasting/optimization path.

Phase 11: group attributions are exact for the chosen finite interventional
background and coalition game, not causal or representative global importance.
Some hybrids are unrealistic; live events do not feed historical model forecasts.
Scenario shocks hold quantity constant and do not rerun the optimizer.
Solver headroom is not an individual decision proof. Trusted offline pickle and
deep verification are required for model recomputation.

Phase 12 remains a local pilot: two shared generated role keys, no individual
user lifecycle, TLS ingress, MFA/SSO, distributed quotas or persistent telemetry.
CI/audit and Docker config supplied but not executed in assistant environment.
The Linux exact-version snapshot is not a cryptographic hash lock. A short
loopback read probe is not public concurrency/latency assurance. See runbook.
