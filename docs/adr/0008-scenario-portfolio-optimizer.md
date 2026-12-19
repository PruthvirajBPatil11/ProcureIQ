# ADR 0008 — finite multiple-choice MILP and modeled CVaR
Status: Accepted for the synthetic offline Phase 6.

Use SciPy/HiGHS with integer option binaries, because units and activation cannot be fractional.
Compute each regime's nonlinear min(quantity, demand) exactly before the solve. Nine joint
market-wide quantile regimes, arising from independent demand/price axes, compress 2,000
stratified instances. This preserves a synchronized downside stress but does not fit a copula;
empirical joint distributions need real data and calibration. Alternative independent
per-position draws could artificially diversify a loss tail, and full Monte Carlo would be
costlier without validated distributions. Alternative LP permits fractional quantities;
newsvendor is single-product; greedy is a useful feasible fallback but not globally optimal.
Use explicit configured capital/exposure limits, lambda, alpha and static risk target. Verify
the actual integer solution in Decimal irrespective of solver tolerances. Record gap/status
and fallback; no automatic trading. Re-screen on budget/risk changes, keep evaluation labels
outside optimizer, and report unused capital. Stop-loss here means a cap on modeled CVaR, not
a live liquidation trigger. The detailed playbook and chronological inventory book remain
later phases. See OPTIMIZER_SPEC.md and PHASE_06.md.
