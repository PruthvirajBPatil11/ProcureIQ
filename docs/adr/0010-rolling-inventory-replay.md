# ADR 0010 — Rolling virtual inventory and latched risk freeze
Status: accepted in Phase 8.

## Decision
Replay held-out forecasts chronologically, with a fixed-holdings incremental MILP on
qualified integer sizes. Preserve already committed capital, exposure and scenario offsets
and reserve cash. Separate matured label release from optimizer inputs. Reuse the Phase 6
economics, risk model and constraints; maintain original funding caps over the entire run.
Do not invoke a new independent plan while another portfolio is held. Do not assume early
release or fabricate actual supplier transactions. Latch risk freeze for the remainder of
a run and emit review-only alerts. Persist daily, trade, event and decision journals with
hashes, and semantically reconstruct them without solving.

## Alternatives
Independent single-cutoff allocations are simpler but double-count repeated opportunities
and spend the same capital repeatedly. Re-optimizing the whole portfolio would implicitly
sell existing prepaid inventory without permission. A pure greedy strategy is fast and
provides a baseline/fallback but can miss combinations. An event-stream broker and
transactional database are not required for offline proof; consider in later phases when
serving and concurrency needs are known.

## Consequences
Time-aware portfolio constraints, capital recycling and reproducible settlement evidence.
The mark is approximate between checkpoints and the nine regimes are illustrative. No
early liquidation or calibrated stop-loss guarantee. The stress overlay is explicit and
reproducible, not a new calibrated market process. A real pilot needs a provider,
contract-valid execution, audit/authentication and monitored operational controls.
