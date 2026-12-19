# Limitations after Phase 3
Default world and labels are synthetic only; actual benchmark files and TBO schema/data pending.
Feature inputs use synthetic event multipliers and noisy search counts; no source confidence
probability, true latent demand, external live weather, FX or production features. Targets are
censored accepted demand / quote / aggregate cancellation proxies, not true demand, paid
price or customer-level cancellation probabilities. Missing historical features remain null.
The static chronological split is not yet walk-forward model training. No trained model,
optimizer, CVaR or stop-loss enforcement, authenticated API, full UI or production deployment.
Phase 2 economics remain simplified single-seed counterfactuals. Docker and hosted CI unverified
locally. Do not use these results for real capital decisions.
