# H5 — Whole-portfolio risk and existing inventory

## What changes

H5 is mandatory for all newly generated buying plans, regardless of demand engine, selected city/period, event sensitivity or mock supplier setting. It retains H1–H4 without changing datasets, model artifacts, dependencies, routes, ledger schema or Docker configuration. The existing H4 per-lot quote, timing and acquisition ceiling remain stand-alone screening; the final portfolio gate may reject those lots. A watchlist is not an approval.

Buying displays Whole portfolio risk, current outstanding inventory, combined cost, modeled tail loss, severe stress loss, caps, breaches and the 12 largest stressed existing lots. The new-plan metrics still refer to the new purchases only. Existing holdings are never automatically sold, repriced or expired. Every purchase remains a manual simulated approval.

## Budget, cost accounting and concentration

Reconcile the ledger in a single transaction and verify the immutable journal and saved approval links. Sum integer paise of each lot's **remaining** units: original units minus sold and expired units, multiplied by original cost. Include every open lot, even if outside the selected destination, travel horizon or forecast engine. Closed lots do not enter future portfolio exposure; their cash and realized P&L already appear in the ledger.

- New expenditure <= manager's entered budget <= available cash.
- Planning envelope = outstanding existing cost + entered new budget.
- The envelope is at most ledger book equity (cash + outstanding cost). It is **not** market value, an additional cash balance or a new source of money.
- Combined invested capital = existing outstanding cost + proposed new acquisition.
- Cash after = current available cash − new acquisition; book equity unchanged at purchase.
- Existing + new cost by each city, supplier and product type may not exceed respectively 35%, 25%, 75% of the envelope (current version-1 config). Original new-only budget concentration limits also apply. Supplier strings normalize whitespace/case; real supplier aliases or parent entities require a trusted mapping.
- Original maximum 12 new integer lots and shared city/date hotel or directed route/date choice groups remain. Active existing choice groups still exclude overlapping new offers.

If existing exposure or modeled downside is already above a combined limit, block any new purchase. A different entered budget changes the envelope and therefore absolute caps; this is a policy decision, not a suggestion that the manager increase their budget. Review holdings or defer new investment. There is no automatic liquidation or invented capital release.

## Existing holding scenario valuation

The 20 scenarios share the same adverse/favorable ordering as the purchase models. For an existing approved lot, use its verified original scenario vector, but remove H3's provisional live-provider uplift. This reuses a known archived forecast, not an updated demand model. If actual commercial forecasts become available, re-estimation with as-of booking pace and current contract information should replace this runoff assumption.

For service date > today and no shared-demand overlap:

1. Remaining modeled demand = max(0, archived no-event demand − settled sold units) in each scenario.
2. Apply time-decay ratio min(remaining calendar days, original lead days) / max(1, original lead days) with integer floor. This is a deliberately conservative linear available-sales-window policy, not a learned booking curve.
3. If asking price increased, multiply demand by old ask / new ask (floor); otherwise no demand increase. If ask reduced, proportionally reduce scenario net price. Never increase modeled net price because of a later ask. Cap net price at current gross ask less configured fees.
4. Scenario recovery = min(remaining lot units, remaining demand) × net price; subtract **all remaining acquisition cost**. Unsold inventory has zero recovery. No additional cancellation or fee deduction is made because original net scenarios already account for them.

If service is due today/past, the lot is manually recorded without a linked forecast, or multiple open lots share the same demand group, use zero recovery in every scenario. This avoids assuming unknown demand, crediting future proceeds for expired inventory or double counting an overlapping forecast. The conservative rule does not change accounting status; recorded sales/expiry remain explicit human ledger actions.

The risk snapshot digest includes every open lot ID, version, remaining units, source plan hash, current ask, groups and scenario valuation; report stores the aggregate and bounded worst-holding rows. It is a reproducible checksum, not an externally signed forecast.

## Correlation, CVaR and separate severe stresses

Combine corresponding scenario indices across **all** existing and new lots instead of adding individually computed CVaRs or assuming independence. This imposes shared adverse demand and price cases; actual cross-market correlations are not known or calibrated.

For the 20 no-event scenario profits P, CVaR = ceiling of the average of the two largest nonnegative losses max(0, −P). Combined risk limit = profile percent × portfolio envelope (conservative 5%, balanced 10%, aggressive 20%, floor paise); keep the same profile-based new-only risk limit on the entered budget. Existing scenario profits already omit the provisional live-event uplift. New live-event uplift may still affect modeled expected contribution in the display, but the MILP decision and constraints use no-event estimates so unvalidated provider upside does not relax limits.

Severe stress: reduce each scenario's net demand by another 20% and net price by another 15%, both floored, then compute all 20 losses with full remaining acquisition cost and zero unsold recovery. Enforce **maximum** stressed loss, not average loss, independently for both the new lot selection and combined portfolio. Stress-loss cap is twice the corresponding ordinary CVaR allowance (10%, 20%, 40% for the three profiles, subject to paise rounding). Chosen stress shock sizes and multiplier are documented engineering assumptions, not empirically estimated percentiles or maximum possible losses.

## Optimization and exact approval audit

The existing SciPy/HiGHS mixed-integer formulation adds fixed holding scenario vectors, separate new and combined CVaR auxiliary variables/constraints, per-scenario severe stress constraints, and headroom in normalized concentration groups. Maximize **no-event expected new contribution minus profile risk penalty times the change in combined CVaR**. The existing CVaR is a constant in the optimization, so only resulting combined CVaR enters the linear objective. Separate stand-alone no-event new objective must also be positive; existing profits cannot waive new-only constraints. Full cash budget need not be spent. If solver times out, returns no verified feasible solution, or exact integer checks fail, return no-buy rather than an approximate unsafe selection. HiGHS has the existing time and relative gap limits; a solution is not a guarantee of globally optimal commercial profit.

The plan stores existing snapshot hash, before/after risk, stress, exposure, and full cash/capital reconciliation. Integer audit after solving checks no-event and actual combined risk, original incremental limits, exact scenario arithmetic, capital and concentration. Approval regenerates options and recomputes holding evidence and complete risk report inside the same write transaction, in addition to original model, event, feedback and quote checks. A stale ledger version or date, changed policy, tampered risk figures (even with a recomputed plan hash), or pre-H5 unapproved draft is rejected; regenerate. Previously approved H1–H4 receipts remain readable/replayable. H5 approval receipts link a risk report checksum. Existing databases need no schema migration. No real booking or automatic liquidation is authorized.

## Test and run

Merge this patch into the existing H4 project root. Preserve data, model files, .env, .git, credentials and volumes. In the existing activated virtual environment:

```powershell
python -m pytest -q
docker compose up -d --build
docker compose ps
```

Open Buying and generate a plan. Whole portfolio risk is mandatory with any forecast mode. Existing lots remain in the calculation even when selecting a different destination/time period. The signed-off simulations are not recommendations to purchase real inventory.

Offline fixture (fixed 23 Dec 2026, temporary ledgers, INR 10 lakh initialized cash, no network/API keys):

```powershell
python scripts/evaluate_h5_fixture.py
```

The fixture compares identical new budgets with and without holdings, plus an unchanged total-envelope case. Full test and fixture outputs are in docs/evidence/h5_tests.txt and h5_fixture.json. Docker/Windows runtime validation remains local to the user's computer. Actual supplier quotes, commercial demand, price elasticity, stress/calibration and correlation require real lawful data; H6 will measure performance in held-out synthetic replay, H7 will harden deployment/workflow and documentation.
