# Phase 5: opportunity screening contract

## Input, timing and lineage

Inputs are the Phase 1 synthetic catalog and prepaid contract rows, Phase 3 observed feature
rows and Phase 4 **held-out** forecast rows. Check all three manifests and hashes and require
matching dataset and feature-set identities, currency, synthetic provenance and split boundaries.
Join by row ID plus product, service date, UTC observed cutoff, product type, currency and lead.
Require forecast demand quantiles ordered and bounded by currently available capacity, positive
ordered price quantiles, valid cancellation shares, matching catalog terms and complete unique
held-out test coverage. Catalog/terms are static in the simulator. A real supplier adapter must
version terms with availability timestamps and actual purchase restrictions.

The decision pipeline does not parse future label, oracle, market-observation history, booking
history or model pickle content. Integrity checks hash related files, including the future labels
and oracle artifact, without interpreting them. Phase 4 predictions were produced by a model
selected/calibrated before the test interval. A separate optional evaluation runs only after
the ranked artifacts are frozen, reads labels and never alters scores or thresholds.

Rank within one UTC observed_at timestamp, not across days. The same product/service date at
different leads represents an alternative decision, not additive opportunities. One candidate
per product/service date/lead. No real purchases or portfolio are produced.

## Screen one minimum-lot pre-buy

Allotment and top-up strategies are deferred; only the hypothetical fully prepaid contract mode
is scored. Terms with partial advance or release are rejected. Use the maximum of contract and
risk-policy minimum lot. Maximum feasible single-candidate units =
min(remaining capacity, floor(budget/effective unit cost), floor(budget*city share/effective cost)).
This is **not** a portfolio constraint solver; it merely rejects a position that cannot fit on
its own. The evaluation size is exactly the minimum lot, not a recommended/optimized quantity.
When infeasible, evaluate zero units and leave economics null; record every feasibility reason.

Economic parameters are shared from configs/backtest.yaml and configs/default.yaml:
- unit cost = round(supplier quote * (1-prebuy discount), cents)
- financed unit cost = unit cost + rounded(unit cost * annual cost of capital * lead/365)
- per-unit salvage = round(unit cost * contract salvage share, cents)
- addressable demand = floor(net-demand forecast * addressable share)
- sale price = round(conditional quote forecast * sale quote multiplier, cents)
- forgone commission = round(sale price * commission rate, cents) per sold unit.

Demand forecasts are already *net* confirmed increment proxies. Cancellation forecast is a
separate aggregate risk screening signal; never multiply net demand by (1-cancellation share).
Prices are future accepted-booking-weighted market quote proxies, not contracted real sale prices.
Acquire cost and financing rounded consistently with Phase 2; no taxes/fees/refunds beyond
the simplified contract assumptions.

## Nine-point deterministic grid

Use three representative values (lower/median/upper) from each forecast with positive scenario
weights [0.2,0.6,0.2] configured in YAML. Combine demand and price independently; nine pairs.
Each pair weight is product of the two marginal weights. These are illustrative stress quadrature
weights, not estimated probabilities. The P10/P90 may be conformally widened; they are not exact
quantile point masses. No covariance, tail dependence or tail extrapolation is estimated here.

For evaluated lot q, per-state sold = min(q, addressable units); unsold = q-sold.
Cash-like contribution = sale*sold + salvage*unsold - financed_cost*q.
Incremental contribution = cash-like contribution - forgone commission*sold.
Capital commitment = financed cost*q. Expected (grid-weighted) incremental contribution and
ROI = weighted incremental contribution / commitment. Expected cash-like contribution is separate.
Downside = weighted max(0,-incremental contribution) over the grid.
Loss weight = sum of weights for negative incremental contribution (not true probability).
Worst grid incremental profit is the minimum of the nine points, not a worst possible loss.
Expected sell-through is weighted sold/q. Median sell-through uses central addressable demand.
Break-even sell-through at median price = (financed unit cost - salvage) /
(median sale minus forgone commission minus salvage); null if denominator nonpositive.
Score = expected incremental ROI - risk_aversion * expected downside / capital.
Output ratios are recorded to 10 decimal places; money to cents, using Decimal. Rank qualified
rows by descending stored score, descending stored expected incremental profit, ascending row ID.
Each rank starts at one per cutoff. Rejected rows have no rank.

## Significance gates

These are economic materiality and risk screens, **not** statistical significance tests.
Defaults in configs/opportunity.yaml: mean incremental contribution at least 25 currency units;
expected incremental ROI at least 5%; median sell-through at least 75%; loss weight at most
35%; predicted cancellation share at most 20%; risk-adjusted ROI strictly above zero.
Capacity, individual budget/city cap, horizon and terms must permit a minimum lot.
Every failed rule is recorded (reason counts overlap). Data missing from historical comparison
stays missing; show observed event count, searches, bookings and prior-year pace for explanation,
but do not fabricate extra event confidence or add duplicate demand effects.
Changing a risk profile changes risk aversion and potentially qualification/order; stop-loss
target is carried in configuration but **not enforced**. The 1M budget and 35% city limit are
illustrative config defaults, not validated business limits.

## Artifact contract

```
data/processed/opportunities/ranking-v1/
  ranking_manifest.json  # source lineage, settings, fingerprint, counts, file hashes
  opportunities.csv.gz   # all screen decisions, lineage join keys, economics, reasons, rank
  daily_summary.csv      # snapshot counts and first-ranked key
data/processed/opportunities/evaluation-v1/
  evaluation.json        # independent after-the-fact audit + content fingerprint
```

Publish to a new directory or fail. Verify file hashes, row uniqueness, timestamp/rank ordering,
disposition and daily counts/top candidate. Verification never loads joblib. Hashes detect
corruption, not authentic sources. Source artifacts remain local and git-ignored.
Qualified decision = "review", never "buy"; no capital is committed. Empty qualifying snapshots
are valid. Preview defaults to the earliest cutoff with qualified rows; optionally supply exact
UTC date with --as-of. No cross-cutoff global rank.

## Isolated synthetic outcome evaluation

After publishing ranks, evaluate the test-label net increment and weighted future quote
(fallback current quote when no accepted bookings). Apply the same minimum-lot settlement
and foregone commission contract. Infeasible rows excluded. Report per-candidate mean
counterfactual realized incremental contribution, fraction positive, fraction negative, mean
loss weight and predicted-vs-realized profit MAE by disposition. On precisely the cutoffs with
a qualified candidate, compare the top rank with two deliberately simple feasible top-one
heuristics: current-quote net unit margin / effective cost, and median forecast scenario
incremental ROI. No realized outcome enters the comparator ranking keys. Median-only is
an additional diagnostic with the same ML predictions but no risk/significance gates.
No sums across cutoffs, no simultaneous budget allocation, no independent-sample inference.
The held-out evaluation is synthetic, correlated and reuses the Phase 4 test set; it is not
evidence of actual TBO returns, nor a substitute for Phase 6 portfolio and multiseed stress tests.
