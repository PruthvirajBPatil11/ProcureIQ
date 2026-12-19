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
