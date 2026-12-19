# Phase 6 — optimizer contract and mathematical model

## Decision scope and input boundary
One independent UTC cutoff of Phase 5's verified held-out ranking artifact, including qualified
and rejected rows. By default use the first cutoff (2026-09-20 in world-v1), not the future best
cutoff. `--as-of YYYY-MM-DD` chooses a known snapshot explicitly. Parse only observed fields and
predictions; verify schema, identities, UTC, capacity and currency. Recompute Phase 5 screening
from raw paired observations/predictions for every chosen budget/profile; never reuse old budget
caps or original qualification decisions. No future labels, oracle, booking file or serialized
estimator is loaded by the optimizer. Future labels are allowed only in the separate evaluation.

The input is a fresh, empty inventory book; projected lead-date alternatives cannot be combined
across cutoffs. Hotel and flight candidates compete in one currency. No mode besides pre-buy is
allocated in Phase 6; no transaction is executed. This is an offline simulated decision support tool.

## Scenario model (explicitly illustrative)
Let the calibrated forecast endpoints/center be P10/P50/P90. Phase 5 maps demand to accessible
units via floor(0.35*net forecast); sale price is 0.95*forecast quote, rounded to cents.
Demand already nets cancellations; cancellation forecast is a screen, not a second deduction.
Use Phase 5 marginal weights 0.2/0.6/0.2. The demand and price indices are independent *axes*,
but all portfolio positions experience the same pair of indices in each state. This common
regime assumption exposes synchronized demand and price downside rather than independently
averaging all positions. It is not fitted dependence, a calibrated predictive distribution,
or 2,000 unique samples. A largest-remainder allocation stratifies the configured scenario count
over the nine regimes (default counts 80, 240, 80, 240, 720, 240, 80, 240, 80).
Identical scenarios compress exactly to nine weighted states; too few scenarios to represent
every state are rejected. There is no stochastic sampling or seed dependence within this phase.
Unmodeled shocks, incorrect marginal weights and simultaneous demand/capacity substitution remain
important risks; stress design and rolling replay are later work.

## Choice formulation (finite integer MILP)
Each qualified product/service date i has allowed quantities q from its minimum lot to
min(remaining capacity, pointwise capital caps, max(minimum lot, high addressable demand)).
Beyond high demand, extra units sell in none of the regimes; with salvage <= financed cost,
removing them weakly improves all regime profits and reduces capital. No approximation is
needed to discard those dominated quantities. Reapply Phase 5 materiality, ROI, median
sell-through, cancellation, loss-weight and risk-adjusted ROI screens to each admissible size
using the compressed scenario weights. A capacity of ten does not mean all ten must be bought.
For each possible quantity use a binary x_iq; no selection means zero units. This multiple-choice
formulation calculates sold = min(q, demand_s) exactly before solving, even if a sale is less
valuable than salvage. It avoids continuous relaxed sales and avoids 2,000 identical rows.

For acquisition c (supplier quote after 10% illustrative discount), finance = round(c*r*d/365),
effective unit cost f = c + finance, salvage = round(c*salvage share), and sale p_s,
incremental scenario contribution is:

```text
sold_iqs = min(q, D_is)
profit_iqs = p_is*sold_iqs + salvage_i*(q-sold_iqs) - f_i*q
             - round(p_is*commission_rate)*sold_iqs
P_s = sum_iq profit_iqs*x_iq
L_s = max(0, -P_s)
CVaR_alpha(L) = min_eta>=0 [eta + sum_s w_s*max(0, L_s-eta)/(1-alpha)]
```

Commission is forgone compared with the no-prebuy commission baseline, not an extra cash cost.
Capital includes acquisition plus reserved financing; no future proceeds reduce it at this cutoff.
All monetary unit components are cent-rounded with Decimal (half up); weighted expectations
may retain fractions of cents. The solver uses normalized floats; an independent Decimal audit
recalculates the actual selected quantities, exposures and weighted tail average.

Maximize expected incremental contribution minus lambda * CVaR_alpha(L).
Use continuous eta >= 0 and z_s >= 0 with z_s >= -P_s - eta. CVaR cap:
eta + sum(w_s*z_s)/(1-alpha) <= budget * stop_loss_pct/100.
Portfolio risk is not the sum of per-position CVaRs. CVaR is the average loss in the worst tail
mass, including fractional regime mass when needed. It is not a worst-case-loss guarantee.
Report minimum modeled scenario profit and modeled CVaR separately.

Other constraints:
* At most one quantity per candidate, integer lots, observed capacity, horizon and currency.
* Total effective committed capital <= requested budget; do not force spending.
* At most 10 active positions by default.
* City capital <= 35% of total budget; supplier <= 25%; flight route <= 25%. Hotel supplier
  serves as hotel grouping in the synthetic catalog. These are budget-relative exposure caps,
  not percentages of invested capital. No hard split between hotels and flights.
* An empty plan is always feasible. With no qualified size, return it explicitly.

## Solver and parameters
SciPy's `optimize.milp` wraps HiGHS; SciPy was already a transitive requirement of the ML stack.
Add it explicitly (`scipy>=1.13,<2`). Binary choices plus continuous tail variables use sparse
linear constraints. No extra server, license fee, commercial solver, or Pyomo/CVXPY layer.
We need an integer solver because fractional rooms/seats and half-active lots are invalid.
An LP relaxation, standalone newsvendor rule, or ROI-only greedy cannot generally solve the
shared constraints. A constrained descending standalone risk-adjusted-ROI greedy baseline chooses
one size per row, never violates a portfolio cap, and only accepts strictly improved objective.
It is intentionally order-dependent; it can use fewer units under the position-count limit.
The standalone Normal newsvendor formula is implemented as an analytical golden benchmark,
not used to size the portfolio.

Alpha 0.95 = worst 5% weighted tail; 2,000 stratified scenarios preserve the existing configured
policy while keeping the nine unique states compact. Lambda 1.0 / 2.0 / 0.5 for balanced /
conservative / aggressive and stop-loss 10% / 5% / 20% are illustrative starting policies.
35% city and additional 25% supplier/route exposure caps reduce concentrated commitments.
The 30-second solver time limit bounds one solve; 0.001 relative MIP gap (0.1%) accepts a
near-optimal result rather than waiting indefinitely. These parameters are not tuned to held-out
profit. HiGHS status 0 is reported as gap target met, status 1 with valid incumbent as
limit-feasible. Report solver gap when available. No incumbent, noninteger incumbent,
exact-audit violation or worse objective than the feasible greedy comparator uses an explicit
greedy fallback; no optimality claim for that fallback. No silent solver failures.

## Acquisition price ceiling
For fixed selected size and model scenarios, find the highest cent-valued acquisition cost that
still passes mean incremental contribution >= $25 and ROI >= 5% (configurable). Recompute financing
and salvage for all tested costs. Search by doubling and cent-binary search; since some sales
occur and salvage cannot exceed acquisition cost, contribution eventually falls below the hurdle.
This is a standalone economic threshold calculated on the discounted acquisition cost, not
the supplier's list quote and not an approved price. It does not independently enforce a
portfolio exposure or CVaR cap; re-optimize before relying on an altered quote.

## Budget sweep & artifacts
Multipliers [0.25, 0.5, 0.75, 1, 1.5, 2, 3] of the selected base budget; each solve re-screens the
same snapshot, uses its own budget and proportional stop-loss target and starts with no holdings.
Budgets represent counterfactual alternatives, never cumulative commitments. Finite difference
in mean contribution divided by budget increment is a diagnostic marginal value (USD/USD);
MILP has no general LP shadow price, and risk-adjusted optimization need not make mean
contribution monotone. Position-level price ceilings and allocation by hotel/flight are returned.

Each plan directory has snapshot.json (typed observed facts and forecasts only), plans.json
(one or more locked alternatives including chosen and greedy allocations, regime profits,
exposures and constraints), budget_summary.csv and plan_manifest.json (hashes, IDs, config,
source lineage, scenario weights, solver version and assumptions). The output directory must
not exist. Publication is atomic after internal verification. Verifier recomputes screening,
all allowed sizes, position economics/ceilings, greedy comparator, aggregate exposures, capital,
CVaR, summary and budget sweep. It checks hashes and accounting, not digital signatures or
solver optimality; source manifest IDs are lineage metadata. Re-running HiGHS may choose a
different equally feasible tied portfolio on another platform/version. Decimal exact feasibility
is always rechecked. No pickle deserialization. A separate post-publication evaluate-plan
command joins strictly future held-out proxy labels for the locked cutoff and compares both
allocations, never using the labels for selection. It is not a rolling inventory simulation.

The static CVaR cap is enforced here; actual position monitoring, date-based liquidation and
cumulative realized stop-loss triggers are Phase 8 replay work. Phase 7 formats the playbook.
