# Phase 8 — chronological rolling portfolio contract

## Inputs and boundary
Verified Phase 5 held-out observations/predictions and Phase 3 labels with matching ranking,
dataset, feature-set, currency, split boundaries and cohort IDs. Re-screen paired observable
rows at the requested policy and budget; do not reuse stale minimum-lot ranks or load model
pickle. Labels are matched to source row identity and isolated in a maturity feed. The feed
allows access for a purchased position only at its service-date UTC midnight (not a real
service delivery timestamp). The allocator receives current candidate options and aggregate
reserve, never future labels. A given product/service-date can be bought at most once.
All purchases are virtual. Phase 7 stays a separate draft export; rolling replay starts empty.

## Daily order
1. Apply known stress onset if configured (simulation only).
2. Settle due holdings using matured purchase-time labels, credit sale and salvage revenue,
   record incremental and cash contribution, and remove capital at cost.
3. Update held marks with today's available forecast checkpoints, otherwise retain last
   seen mark. Log both current refresh count and max mark age. Emit review alerts once per
   reason/position (median sell-through, cancellation gate, observed-booking proxy checkpoint).
4. Recompute joint scenario CVaR with realized incremental P&L and held marks. Latch freeze
   if realized net incremental loss is positive and >= target, or projected CVaR > target.
5. If not frozen, choose qualified additions in a fixed-holdings MILP; no holding resize,
   no duplicate inventory. Reuse Phase 6 size enumeration and common nine regimes.
6. Exact-audit candidate membership, cash, original budget, active position count, city,
   supplier and route caps, risk and objective. Record virtual purchases and daily state.
7. Continue through final service-date maturity, including monitor-only days after final
   decision cutoff. Optional --days limits purchases, not held mark refresh or runoff.

## Accounting and optimization
Let B be original budget; C cash, K financed commitments, P cash profit and I cumulative
incremental contribution. C+K=B+P. Cost is reserved including modeled financing when
virtual inventory is bought; C decreases by the same amount K increases. At service
settlement, sold units = min(purchased, floor(addressable_share * net confirmed increase)).
Sale price is the weighted market quote proxy from the purchase's label (or original
market quote if no future bookings), adjusted by the sale quote multiplier. Sale revenue
and unsold salvage are credited; cash contribution = sale + salvage - financed cost.
Incremental contribution = cash contribution minus commission forgone on sold units.
No-prebuy incremental contribution is zero by definition, not a total business revenue model.
Financing cost and commission forgone are separately recorded in the trade ledger.

New lots fit min(C, B-K), residual cap by each exposure group based on B, residual position
count and one-size-per-product/service-date. Profits can replenish cash but cannot increase
the original concurrent capital or concentration caps. In regime j, total projected
incremental contribution = I + sum(held mark profit_j) + sum(new choice profit_j).
The solver maximizes regime-weighted mean minus risk_aversion * CVaR of nonnegative loss;
CVaR is limited by original budget times stop-loss percentage. SciPy/HiGHS handles integer
lot choices; an exact Decimal audit rejects any tolerance-violating result. A feasible
risk-adjusted ROI greedy comparator is available and used as fallback if solver fails or
returns a worse objective. Solver gap target and time limit inherit optimizer.yaml.
Risk Aversion 1.0, alpha .95, 2,000 weighted instances compressed to nine common regimes
are inherited illustrative choices from Phase 6, not calibrated joint probabilities.

Held demand mark = max(0, current confirmed - purchase confirmed + forecast remaining
net units) times accessible share, floored. Latest predicted remaining sale quote is a
proxy for all potential sales; actual weighted price appears only when settlement matures.
The held cost and salvage are fixed at acquisition. Current median sell-through risk
and cancellation forecast act as review alerts. At service date minus two days, if
observable purchase-relative net confirmation proxy times accessible share is below 60%
of held units, flag review (not an actual inventory sales count). Use latest observation,
reporting age. On freeze, no new commitments for remainder of run even if risk later
improves. No real funding, approvals, stop order or automatic early liquidation; pre-buy
supplier terms provide no assumed early release. A realized loss can exceed the cap.

## Why these replay defaults?
| Setting | Value | Rationale |
|---|---|---|
| stress_start | null | Default is unperturbed synthetic history. |
| stress_demand_multiplier | 1 | Do not change demand except an explicit stress overlay. |
| stress_price_multiplier | 1 | Do not change the sale proxy in the normal run. |
| checkpoint_days_before_service | 2 | Reuse Phase 7's illustrative pre-service review time. |
| minimum_proxy_sell_through | 0.60 | Reuse Phase 7's review threshold; indicative not calibrated. |

The separate adverse profile starts 2026-09-21 (after first cutoff of default world), with
0.10 demand multiplier and 0.50 sale price multiplier. These are deliberately severe
demonstration settings designed to exercise freeze logic, not probabilities or predictions.
On/after onset, marks haircut total purchase-relative modeled demand and sale price; new
screening haircuts forecasts; matured labels haircut total purchase-relative net demand
and price. This intentionally affects modeled settlement proxies even for pre-onset
acquisitions; it does not regenerate bookings or rewrite historic observations/quotes.
Before onset there is no influence on decisions. Actual supplier terms would need
contract-specific early exit, cost, price and cancellation modeling.

## Report contract & verification
- daily.csv: dates, options, purchases, active and matured positions, cash, cost equity,
  incremental/cash P&L, drawdown from peak realized incremental P&L, pre/post CVaR,
  freeze, max exposure by group, mark freshness and solver status.
- trades.csv: one mature acquisition per row, purchased/sold/unsold, acquisition and
  financed cost, cash proceeds, salvage, financing, commission and contribution.
- events.jsonl: ordered sequence, virtual buys, settlement, review, stress and stop-loss.
- decisions.json: daily selected sizes and solver status for deterministic replay audit.
- summary.json: aggregate results and control status.
- replay_manifest.json: source IDs, settings, file size and SHA-256, run identity.

Publish all artifacts to a new directory through staging. Verify hashes, ID lineage,
then reconstruct the full chronological ledger with saved choices and exact feasibility
and comparator checks, without calling the MILP or unpickling models. Compare every
CSV row, summary, decisions and event. A rehashed manipulated P&L is rejected. No cryptographic
signature, optimality proof or execution authorization is provided. The API is still liveness-only.
