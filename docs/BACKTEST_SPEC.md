# Backtesting model and settlement contract

## Evaluation timeline
The default 365-service-day evaluation interval is the last year of the Phase 1 world.
Use a single pre-buy decision for each eligible product/service-date at T-14, not a fresh
budget for each day. Historical comparator is the completed same-weekday service date 364 days
earlier, not a future sale. Its final checkpoint timestamp must be strictly before decision.
A candidate contains decision-time quote, confirmed units, available capacity, searches, bookings,
known event IDs and past completed net-increment proxy, never future settlement fields.
The loader uses validated observations and groups by product/date. It does not consume oracle rows;
it verifies the Phase 1 dataset manifest including the oracle file's integrity. The clairvoyant
hindsight comparator sees settlement outcomes in a separate explicit branch, not in policy inputs.

## Assumptions and economic interpretation
See configs/backtest.yaml. Both hotel and flight rate-plan/route slots are simulated independently.
- Supplied market quote at decision is observable. Acquisition cost = supplier quote times
  (1 - prebuy_discount). Financing reserve per unit = rounded unit cost times annual cost of
  capital times days held / 365; cents rounding half-up.
- Sale proxy = weighted future checkpoint market quote by accepted gross booking count times
  sale_quote_multiplier, or decision market quote when future booking count is zero.
  Current/future checkpoint quote is not an actual paid price or refund. This is a
  counterfactual price-taking assumption, with no effect of procurement on market prices.
- Realized addressable sales = floor(addressable_share * max(final confirmed - confirmed at
  decision, 0)). This is a deliberately simple net-increment proxy using accepted demand
  (not latent rejected demand); past and new bookings are not individually linked across
  cancellation cohorts. It can understate demand; it is not an estimator of actual TBO share.
- Reserve quantity no larger than capacity minus confirmed at decision. Allotment/top-up terms
  not executed in this phase. Same rules and settlement opportunities apply to all policies.
- No-prebuy contribution = assumed commission per addressable unit (rounded per unit), common
  across policies. Purchased sales substitute for commission, not double-counted as new revenue.
- Sold units = min(bought, addressable). Unsold units = bought - sold. Salvage defined by supplier
  terms; default pre-buy nonrefundable. Cash-like profit = sale revenue + salvage - cost - finance.
  Incremental contribution = cash-like profit - forgone commission of sold units. Total modeled
  contribution = common baseline commission + incremental contribution. All measures exclude
  unmodeled taxes, fees, overhead, liquidity constraints and real contract/payment behavior.
- Outstanding effective capital <= chosen budget, city cap <= configured fraction of budget,
  active positions <= configured concurrent limit, lots >= max(contract minimum, policy minimum).
  Settlement releases commitments before same-day decisions. This is a **fixed revolving
  commitment limit**, not a loss-depleted cash balance or financing guarantee.
- A later phase must implement cash ledger, transaction-level refund accounting, liquidation
  rules, stop-loss triggers, forecast scenarios, CVaR and real contract constraints.

## Baselines
1. no_prebuy: no acquisition; common commission only.
2. last_year_same: past net increment * growth * addressable share, rounded down, gated by lot
   and indicative positive per-unit incremental margin. Rank by margin/effective cost.
3. buy_all_hot: buy remaining capacity when observable occupancy passes threshold or known
   event flag is set; ranked by occupancy and event flag.
4. random: deterministic seeded random ordering and lot size.
5. oracle_reference: clairvoyant greedy hindsight with actual settlement outcomes; ranked
   by incremental contribution per committed cost. A **reference**, not a deployable or
   mathematically optimal upper bound. Signed gaps may be negative on other worlds.

## Metrics
- Incremental ROI = realized incremental profit / cumulative acquisition spend, not annualized.
  No purchases => null sell-through and ROI, not 0%.
- Max realized incremental drawdown = maximum prior daily peak minus cumulative daily realized
  incremental contribution, starting at 0. Not mark-to-market, VaR, CVaR or maximum intraday loss.
- Worst day and losing positions expose risk hidden by daily aggregate drawdown.
- Sell-through = sold/bought. Unsold acquisition cost is gross cost before salvage.
- Peak budget utilization = maximum outstanding effective capital / configured budget.
- Signed gap = hindsight greedy incremental contribution minus strategy contribution; not exact regret.

## Artifact contract
Output directory contains metrics.csv (summary), daily.csv (dated outcomes/commitments), trades.csv
(executed decision audit and settlement), backtest.json (settings, IDs, assumptions, metrics,
SHA-256 and output file sizes). Atomic publish, no overwrite; verify-backtest detects report changes
but does not authenticate provenance. Data and results are git-ignored; compact measured evidence
is checked into docs/evidence. Use the same dataset/settings and dependency versions for repeatability.
