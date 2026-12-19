# Limitations after Phase 5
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
No optimizer, CVaR or stop-loss enforcement, authenticated API, full UI or production deployment.
Phase 2 economics remain simplified single-seed counterfactuals. Docker and hosted CI unverified
locally. Do not use these results for real capital decisions.
