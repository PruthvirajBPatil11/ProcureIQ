# H3 — Opportunity ranking and bounded live-event intelligence

## Scope

This merge-only patch adds a ranked opportunity list to the existing Buying page. All 15 markets, the H1 commercial archive, H2 pretrained models, earlier ML, original simulator, INR budget, audit, Groq wording and five-page manager remain. It uses existing PredictHQ ingestion (worker and credentials unchanged). No real supplier, bookings, prices or available inventory are supplied. A provider event is evidence of an event report, not validated travel purchasing demand.

## Ranking and screening

Generate candidates using the selected buying period, budget, city, verified calendar and catalog. Weekly H2 scans future daily dates; longer periods sample a monthly representative and at most one distinct exact calendar date, plus at most one high-relevance provider date per market/month if event sensitivity is enabled. A focus date remains exact. All three named hotel alternatives still share a city/date choice group; the optimizer cannot double count it.

For each lot size (5, 10 or 20), model profit in 20 assumed scenarios as:

```
profit_s = min(lot_units, net_demand_s) * net_selling_price_s - acquisition_cost
```

Only positive expected contribution and affordable concentration-compliant options enter screening. The optimizer still independently selects a portfolio with integer lot, budget, exposure and CVaR constraints. Ranking does not prune profitable alternatives or override that portfolio objective.

Rank review score in basis points (100 bp = one percentage point):

```
expected_return_bp = expected_contribution / acquisition_capital * 10000
tail_loss_bp = modeled_90pct_CVaR / acquisition_capital * 10000
score = expected_return_bp - risk_profile_penalty * tail_loss_bp
        + scarcity_bonus_bp - historical_availability_penalty_bp
```

H2 stockout probability and rejected/total booking requests from prior same-lead profiles contribute a combined scarcity bonus up to 500 bp (350 and 150 respectively). The historical available-units/lot-size ratio contributes a shortfall penalty up to 500 bp. These are documented policy weights, **not statistically fitted or commercial confidence scores**. Rejecting all historical low-stock options would falsely treat old observations as live supply. Unknown H1 headroom in earlier ML and simulation contributes neither bonus nor penalty. Current supplier availability is always unknown and quote status is modeled/not confirmed. H4 will provide mock quote availability and expiry contracts; only real authorized provider data can validate supply.

Show the best-ranked lot per product/date and up to 12 review rows. The optimized portfolio may select another lot size or a lower-ranked item because of portfolio constraints. The shortlist is not a recommendation to purchase all items. Display selected lot rank, expected profit/downside, forecast stockout proxy, prior availability, event source and no-event comparison. Individual candidate rank cannot override limits.

## Event sensitivity — explicit opt-in, H2 only

The checkbox **Test fresh event demand upside (History-based ML only)** defaults off. It does not train or modify the H2 artifact. It evaluates a provisional upside assumption on top of the H2 net-demand scenarios after settlement feedback. Earlier ML and original simulation continue to use provider evidence only for explanation.

The normalized provider store already verifies batch and row hashes and flags stale snapshots after a failed fetch or age limit. H3 additionally requires:
- Full latest successful (not partial) provider snapshot for that city.
- Retrieval no more than 24 hours old, not future-dated, valid first-seen and provider update time.
- Event review priority, rank at least 60, exact city, supported travel-generating category (conference, expo, concert, festival, performing arts, sports), matching service date within the provider dates and 45-day live coverage.
- Unknown/low rank, public holiday, observance, uncertain/missing dates, partial or stale batches, ambiguous source IDs across cities, conflicting duplicate IDs, truncated or oversize feed fail closed for numeric adjustment.
- Duplicate reports cannot stack; even overlapping different events use only the strongest ranked match.
- Any overlapping modeled H2 calendar category suppresses additional event uplift to avoid double counting. Live event date selection can still introduce a review candidate.
- Source provider and exact record ID, rank, date window, retrieval/first-seen/update times are frozen in the immutable plan. The trusted provider documentation link is context, not proof of commercial data.

Ranks 60–79 permit up to **5%** assumed favorable-scenario net-demand uplift; ranks 80–100 permit up to **10%**. Integer floor means small forecasts may increase by zero. These are deliberately conservative scenario-policy assumptions, not learned coefficients or a percentage demand prediction. No attendance-to-booking conversion is invented. Prices, acquisition quotes, cancellation model and the two adverse scenarios stay unchanged. No provider reports means no uplift, not an assertion that no events exist. The worker's bounded provider search is not comprehensive coverage.

## Counterfactual and approval

The no-event comparator removes the provider sensitivity for the **same selected lots**; it does not remove the synthetic calendar effects already built into H2 and does not rerun portfolio optimization. Every admitted lot must already have positive expected contribution without the provider uplift. A selected portfolio must also pass the exact no-event audit with positive risk-adjusted objective. If the event-sensitive portfolio fails this condition, return a no-buy result instead of accepting speculative upside. There may be other baseline alternatives; regenerate with sensitivity disabled to compare a separately optimized baseline.

The plan contains:
- model/catalog/market/policy and immutable plan checksums;
- ranking algorithm version, ranked count and bounded shortlist;
- server-selected event snapshot and event record digest (not client-provided values);
- selected lot base and adjusted scenario demand, unchanged prices and evidence;
- exact same-lot no-event capital, expected contribution, CVaR, objective and exposure metrics.

Approval checks ledger revision, date, budget, model, catalog and policy as previously; it additionally rereads eligible live evidence if event sensitivity was enabled, rejects changed/retracted/stale records, and independently reconstructs offers, ranking, scenario arithmetic and the no-event constraint. Refresh of an otherwise identical event with a different retrieval time requires regenerating the draft. Empty eligible evidence may remain empty without the provider working, because no provider uplift is used. No purchase occurs without explicit manager confirmation and no supplier transaction is authorized. Old H2 drafts without H3 fields retain their legacy approval audit.

Simulated outcomes remain in Performance and Audit, but event-adjusted lots are excluded from the H2 downside correction and shadow comparison to avoid learning an unsupported event uplift. Calculations are deterministic; Groq can arrange wording but cannot change amounts.

## How to run

Merge H3 into the clean H2 project; preserve .env, .git, all datasets, models, credentials, and state volumes. No dependency installation, training, migration or H1 regeneration is needed. This patch includes the Windows SQLite test cleanup fix.

```powershell
cd E:\ProcureIQ-Clean
python -m pytest -q
docker compose up -d --build
docker compose ps
```

Open Buying, choose History-based ML, budget within available cash, period and destination. Generate a normal plan; expand Ranked opportunities and evidence. Then explicitly enable the event sensitivity checkbox and generate a new plan. The no-event same-lot comparison appears before confirmation. If the feed is missing, stale or partial, the baseline plan still works without uplift. Real live events depend on configured valid PredictHQ credentials and successful worker refresh. No new API key is needed. Do not reset the budget or existing holdings to try this feature.

Offline reproducible test (no network or credentials; uses temporary test state):

```powershell
python scripts/evaluate_h3_fixture.py
```

The fixture record is deliberately artificial. It proves integration, scenario calculations, ranking and audit, not the accuracy of real event demand. See docs/evidence/h3_fixture.json and h3_tests.txt.

## Remaining

H4 will implement mock quotes and explicit real integration interface; assess buy-now versus wait, executable lot/expiry/price ceilings and recommended resale prices. H5 will incorporate existing holdings in risk. H6 will replay held-out synthetic outcomes with competing policies; H7 will validate operational controls and documentation. Commercial validation still depends on lawful actual TBO/contract data and prospective test.
