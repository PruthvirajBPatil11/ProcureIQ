# H4 — Mock supplier quotes, timing, quantities and selling prices

## Scope and how to use it

H4 is a merge-only update to H3. The existing 15 markets, 45 named hotels, calendar and market datasets, H1/H2 forecasting artifacts, earlier ML, simulator, optional H3 event sensitivity, INR ledger, five pages and manual approval remain. No runtime dependency, retraining, migration or new credentials.

In Buying, **Use mock supplier quotes, timing and price optimization** defaults on. Uncheck it to compare the existing H3 policy. Programmatic API clients explicitly enable H4 with `supplier_strategy: true` in the existing strict POST /api/v2/buying/plans request; omission preserves H3 compatibility. It works with any of the three demand engines. For comparison, run the same inputs with the checkbox off. Different policies may correctly choose zero items.

After Find purchases, expand **Supplier quotes, timing & selling prices**. The selected rows show the exact mock quote and available/minimum/step quantities, quote expiry in IST, maximum stand-alone buying price, gross recommended ask, each tested selling-price alternative and the buy-now/wait comparison. The watchlist shows separate lot-size decisions that prefer a later review. It never automatically schedules or commits a future purchase. Another lot size of the same inventory can still qualify now.

## Supplier adapter contract and quote lifecycle

`src/procure_iq/manager/suppliers.py` is a read-only adapter protocol with a normalized immutable Quote record. The mock provider generates independent deterministic quotes per catalog product/service-date and 30-minute UTC window. Gross INR acquisition unit price is the underlying simulated/model quote multiplied by a deterministic 97–103% factor, rounded up in paise. Stock is 5–30 units, step 5; minimum either 5 or 10 units. These are policy assumptions, not current TBO or property availability. If available stock is below minimum, that quote cannot be used. It is not a stock hold or reservation. Same-day purchases are not quoted.

Fields: provider, adapter version, quote checksum ID, exact product and supplier, service date, currency, price, available units, minimum units, lot step, issue time, expiry and provenance. SHA-256 detects mismatch, not a cryptographic supplier signature. The adapter returns None for unavailable quotes. Verify the type, identity, provenance, currency, exact integer nonnegative quantities/price bounds, quote time interval and checksum. The simulation permits only the mock provider/version; any real integration requires an authorized adapter, supplier-specific terms, validation and separate execution safeguards. There is deliberately no booking or reservation method, no outbound supplier request, and no automatic real repricing.

Lot quantities retain the existing 5/10/20 policy. Filter on minimum, step, available quantity and budget/exposure before optimization. All three hotel alternatives remain a shared city/date choice group; only one option can be selected. Existing open group exclusions remain. This is not proof of real supplier inventory or of stock independence across other actual contracts.

The generated draft stores the exact quote evidence and policy version. Approval requires a fresh, identical quote and unexpired window, recreates all candidates from the original model inputs, independently reruns supplier/lot/price/timing/ranking and scenario checks, and then checks quotes again at journal commit. If a quote has expired or changed, regenerate; the original budget stays unchanged. A replay of an already recorded approval returns its existing receipt. The final journal records quote evidence and strategy version; manual simulated price changes remain separate. H3 drafts remain compatible.

## Price search

For each eligible size, examine gross asking prices at 95%, 100%, and 105% of the model's gross median/reference ask (after any pre-existing price feedback haircut). Round money to integer paise. These are candidate prices, not a continuous optimum. The purchase quantity is integer, and the entire acquisition cost is paid even if inventory remains unsold (zero recovery). The model already produces cancellation-adjusted demand and fee-adjusted scenario receipts. H4 does not subtract cancellations or fees a second time.

Assumed local price sensitivity: demand multiplier = 1 − 1.2 × relative change in gross ask. A 5% discount implies up to 6% additional net demand; 5% higher price implies up to 6% less. Floor units and clamp the two adverse cases to no improvement under a discount. This is an explicitly uncalibrated linear elasticity policy; no actual price elasticity estimates are available. Price scenario receipts are scaled relative to existing net outcomes, capped by gross ask less configured fees, and never increase in the two adverse cases. Any H3 no-event demand comparator gets the same price response. No actual price change occurs outside the simulated manager ledger.

For each trial:

- Scenario units sold = min(lot units, adjusted net demand).
- Profit = sold units × modeled net receipt − full quoted acquisition cost.
- Expected contribution = mean of 20 scenario profits (floor integer paise).
- CVaR = ceiling of average of the two worst nonnegative scenario losses.
- Objective = expected contribution − risk-profile penalty × CVaR. Internally twice-objective is integer, so the 0.5 penalty is exact.

Keep price trials with positive risk-adjusted objective in both event and no-event cases, and stand-alone tail loss within the selected budget's risk limit. Choose the eligible price with the largest objective, preferring the reference price on ties. Retain one price per size for the existing portfolio optimizer; this is not a joint global price/substitution optimization. The price trials and recommended price are audit evidence.

## Maximum acceptable acquisition price

For the chosen sale price and lot size, search the positive integer-paise acquisition prices up to the strictest stand-alone city/supplier/type capital cap divided by units. Recalculate no-event expected profit and tail risk at each proposed price. Since increasing the acquisition price shifts all scenario profits downward monotonically, binary search finds the largest cost satisfying positive risk-adjusted objective and the per-lot tail-loss limit. This ceiling is a review threshold, not a supplier negotiation guarantee. It does not guarantee that the changed cost would fit the **whole** portfolio or the timing gate; regenerate for any price change.

## Buy now versus wait

Only presently economically viable, quote-feasible lots enter this timing comparison. A currently infeasible or uneconomic product is screened out, not a future demand prediction; a future quote may change that. Compare the same lot and selected sale price under 20 modeled scenarios. The review delay depends on time until service: 1 day (2–7 day lead), 3 days (8–30), 7 days (31–90), 14 days (>90), shortened to leave at least one day before service. At lead <=1 day there is no later pre-service buying window. The exact existing quote expiry is the buy-by approval deadline for the current mock quote; it is **not** a claim about the latest commercial purchasing date.

Assumed future quote moves and remaining stock:

| Scenario indices (0-based) | Later acquisition cost vs today | Available units vs today |
| --- | ---: | ---: |
| 0–4 | 112% | 40% |
| 5–11 | 105% | 70% |
| 12–19 | 97% | 100% |

Use ceiling-rounded acquisition cost and floor-rounded stock. Preserve the current forecast sale receipts/demand, with no future data. At the later review, simulate acquiring the whole lot only if available, within the original per-lot capital cap and at/below the no-event acquisition ceiling; otherwise no acquisition and no profit. The feasible-scenario count is not the probability of actual supply. This is a conditional wait policy, not a forecasted future quote; it ignores lost bookings during the delay and future changes to demand, fees or other portfolio commitments. A live commercial policy would need updated search/booking data and contracted quotes at each decision point.

If modeled wait objective is greater than buy-now objective by more than 2% of today's capital and wait CVaR is inside the risk limit, defer the lot; otherwise pass the buy-now candidate to H3 rank and the existing solver. This 2% margin is a documented policy choice, not fitted. Deferred items are an informational watchlist, capped to 12 unique product/date rows. The watchlist compares objectives; expected profit alone can be lower when waiting reduces downside. It does not optimize a multi-period portfolio or reserve inventory. These limitations are why no later acquisition is executed. Portfolio risk still applies to the new allocation only; H5 will include holdings.

H4-adjusted settlements remain in actual simulated accounting and forecast-vs-outcome evaluation, but are excluded from the previous cohort correction/shadow learner because pricing and timing actions confound the old baseline. H3 event-adjusted lots remain excluded as before. Groq can reorder verified explanations and cannot calculate/alter inputs, quotes or amounts.

## Reproduce and install

Copy the contents of the patch's ProcureIQ-Clean directory into your existing project. Preserve all data/models, .env, .git, ledger, credentials and Docker volumes.

```powershell
cd E:\ProcureIQ-Clean
python -m pytest -q
docker compose up -d --build
docker compose ps
```

Check Buying with History-based ML and all cities, yearly, using a budget within available cash. For validation of other periods, do not force a purchase if the gates reject all opportunities. For expiry testing, generate a new plan and wait until its displayed quote expiry before confirming; approval must fail and cash remain unchanged. Never reset your existing opening balance to test this patch.

The offline fixture uses a temporary ledger, fixed date 23 December 2026, simulated INR 10 lakh budget and all four horizons for H2, plus both earlier engines. It uses no network, credentials or real supplier API:

```powershell
python scripts/evaluate_h4_fixture.py
```

See docs/evidence/h4_fixture.json and docs/evidence/h4_tests.txt. Evidence is synthetic only; there is no measured TBO profit, supplier availability or real price elasticity. Docker and Windows runtime verification are to be run on your computer.

## Remaining

H5: portfolio-wide current holdings, stress and incremental exposure. H6: temporally correct held-out replay, baseline comparison and downside/availability evaluation. H7: deployment, safety, final documentation and demo. Real commercial sign-off remains blocked by lack of actual historical TBO data, authorized supplier API and prospective testing.
