# Demonstration
Phase 2: verify the Phase 1 full world; run backtest (7-day smoke and 365-day comparison),
verify report checksums, inspect metrics.csv, daily.csv and trades.csv. Contrast same-market
incremental contribution vs no-prebuy; show limitations, losses and hindsight reference label.
Phase 5: rank-opportunities, verify-ranking, ranking-preview for one cutoff, independently
evaluate-ranking; inspect rejected reasons and risk profile variant. Explain loss weight as
scenario proxy, minimum-lot preview versus purchase quantity, and absence of portfolio allocation.
Planned final demo: varying budget, optimized plan, risk, event, stop-loss replay, playbook.

Phase 6: optimize-portfolio, verify-plan, plan-preview; show the selected integer quantities,
unspent capital, CVaR loss limit, worst modeled regime and a standalone price ceiling.
Run budget-sweep; explain why $250k–$3m is flat. Run budget-sweep --budget 10000 --out
data/processed/plans/sweep-low-v1, show budget_summary.csv and the $5k mixed hotel/flight
plan. Show conservative target (5% vs 10%) but explain why allocation is unchanged with
zero modeled tail loss; risk-sensitive golden test demonstrates the constraint. No real trades.

Phase 7: generate-playbook and verify-playbook; open playbook.pdf. Start with the summary
(budget/capital/profit/unused capital), show human review gates, then one position with
quantity, observed cost, standalone ceiling, modeled sale quote, buy-by and exit checkpoints.
Open the $5k mixed playbook from sweep-low-v1 for a hotel example. Show why unconfirmed
hotel requests are separate from selected pre-buy inventory. Finish with the source IDs
and JSON/CSV verification result. All dates are historical and triggers are not live.

Phase 8: live-replay, verify-replay, open daily.csv and trades.csv. Show current cost-based
book equity = available cash + committed capital; terminal holdings zero. Explain why default
position cap results in only three acquisition dates despite 87 decision cutoffs.
Use the same $5k budget in normal and stress configurations. Show the first stress_started
and stop_loss_freeze journal events, compare day-before and day-of, prove all subsequent buys
are zero, let outstanding pre-buy contracts settle, and show the realized loss exceeding the
target. Explain that a freeze protects against *new* commitments and does not guarantee an
actual maximum loss. Show position review alerts and observation age; no early release terms.
Verify each artifact and decision reconstruction before displaying the evidence.

Phase 9: start Uvicorn and open http://127.0.0.1:8000. The Planner tab shows the verified
default playbook; switch budget to 5000, balanced, 2026-09-20, and simulate. Show the
independently recomputed quantities, capital used, unspent capital, modeled CVaR cap and
downloadable PDF. Open Opportunities, filter hotels and inspect a row's historical P10,
P50, P90 and remaining demand; describe the recorded screening profile. Market Replay:
select standard and stress, wait for verification, use the day slider or Play, show
freeze event on 2026-09-21 and all later new purchases zero. Contrast modeled tail-risk
target with realized proxy loss. Data & Evidence: show readiness and ranking ID, API
schema, saved run evidence. No real orders; all outputs are drafts or simulated journals.

Phase 10: scout-events, verify-event-scout. On Event intelligence select 2026-09-29
and Disruption review. Show Mumbai's synthetic weather announcement, known_at,
existing factors, overlapping ranked inventory including rejected rows. Compare
2026-09-28; the weather event is not yet visible. Explain that forecasts are already
event-aware and remain unchanged; no double adjustment. Show the separate demo
operator notice absent at Sep 21 midnight, present Sep 22; unverified, no multiplier,
no order action. Do not present mock notice or simulated weather as real news.

Phase 10.1: run fetch-live-events --city Bengaluru --providers weather --weather-mode demo,
verify-live-feed and open Live signals. Show fresh real weather rows, UTC ingestion,
source attribution and missing/not-fetched PredictHQ status; do not pretend events
were retrieved without token. With configured licensed token run --providers predicthq
and inspect real provider IDs/revisions. Contrast with historical event widget; no
forecast or portfolio changes. Discuss live weather review rules vs official warnings.

Phase 11: build explanations offline, verify deep, open Opportunities and choose
the first ranked row at the initial cutoff. Point out baseline plus signed
group effects equals model prediction; show failed gates on a screened row,
fixed-lot sensitivity and planner constraint headroom. Explain that only a
selected cohort has generated attribution; no causal or real-profit claims.

Phase 14: follow MENTOR_DEMO_GUIDE.md and ProcureIQ_Demo_and_Viva_Guide.pdf for
the complete three-person walkthrough and preflight. Capture real stakeholder
feedback in MENTOR_FEEDBACK_TEMPLATE.md. Keep existing artifacts and credentials;
the Phase 12 runtime is unchanged.
