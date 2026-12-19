# Limitations after Phase 7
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
weights, no calibrated joint scenario dependence. No rolling holdings, live stop-loss,
authenticated API, full UI or production deployment. Single-cutoff proxy outcomes are not trades;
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
