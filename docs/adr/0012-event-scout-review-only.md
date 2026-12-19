# ADR 0012 — Point-in-time, provenance-separated event review

Status: accepted for synthetic historical decision workspace.

## Decision
Reconstruct known event matches from original dataset and held-out ranking.
Separate simulator factors from unverified operator notices. Never apply new
event factors to already event-aware forecasts. Require published and first-seen
UTC times, explicit city/service dates, source reference, bounded inputs,
deterministic rules, checksums and semantic reconciliation. Serve one cutoff
through the existing same-origin API and a new tab.

## Alternatives
Live web search, LLM extraction and automatic multiplier adjustment were
rejected for this phase: no licensed/live event feed, no calibrated event
impact, no trustworthy historical ingestion ledger. These could introduce
leakage, duplication and fabricated confidence. A source connector with
immutable ingestion, review and validated backtests is a separate pilot gate.

## Consequences
Reproducible surveillance without new dependencies and no change to optimizer.
Coverage restricted to catalog city, historical ranked service dates and explicit
notice inputs; event matching is not causal evidence. No predictions for new dates.
