# ADR 0007: deterministic economic screening before portfolio optimization

Status: accepted in Phase 5.

Do not order candidates using only demand or expected sale-price appreciation. Score a
minimum viable prepaid lot with incremental contribution after foregone commission and
financing, compare downside-weighted ROI, and screen on configured economic materiality,
sell-through, capacity, loss proxy, cancellation and individual affordability.
Using Decimal and independent weighted forecast representatives keeps the calculation
transparent, auditable and cheap. A fitted joint distribution or scenario optimization could
better estimate correlated adverse outcomes, but is not justified by this single synthetic
dataset and remains Phase 6 work. Use cancellation forecasts as a separate screen because
net demand already reflects cancellations. No new ML fit, no future labels in ranking.
Store every decision, including rejection reasons, in cutoff order; avoid comparing
unavailable future quotes or mixing different dates as simultaneous opportunities.
Measure isolated counterfactual results after publication. No capital allocation or real
recommendation; return review candidates for a later optimizer and human approval.
