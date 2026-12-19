# Phase 1 — Data contracts, provenance and timing

## Generated artifact
`procure-iq generate-world` writes six deterministic gzip CSVs plus manifest.json into a new
directory. It refuses to overwrite a dataset, validates each checkpoint, checks aggregate inventory
conservation and publishes an atomic directory on success. The data directory is ignored by Git.

| File | Grain and purpose |
|---|---|
| catalog.csv.gz | Stable product ID; hotel supplier/rate plan or flight route/departure slot |
| supplier_terms.csv.gz | Hypothetical pre-buy, allotment, top-up terms per catalog product |
| events.csv.gz | Synthetic event window and known_at timestamp; only visible after announcement |
| market_observations.csv.gz | Product/service-date/lead checkpoint with capacity, accepted bookings, cancellations, confirmed inventory, searches, market and supplier quote, known event IDs |
| booking_records.csv.gz | Accepted booking/cancellation cohort by channel at checkpoint; canonical fields plus ID/currency/provenance |
| oracle_outcomes.csv.gz | **Evaluation-only:** requested, accepted and rejected latent demand at checkpoint |
| manifest.json | Seed, config/settings hashes, engine version, source calibration metadata, date range, counts and SHA-256 per file |

Map between synthetic columns and proposed TBO columns in configs/tbo_schema_map.yaml;
actual schema must be agreed before building the real connector.

## Temporal correctness
Date range is service dates in [as_of minus history_months, as_of); the service_date is inclusive.
Each product/date has six checkpoints in configurable descending lead buckets. Timezones are
UTC for this synthetic world: lead zero is a midnight checkpoint ahead of synthetic departures.
Event effects start only when known_at <= observed_at and service date falls in their window.
Earlier bookings can be cancelled on later checkpoints, with channel-specific constant per-checkpoint
hazards (more cancellation exposure for earlier bookings). Cohorts do not preserve individual
booking IDs or original paid/refund prices; price is a current quote, not cash accounting.

Search counts are a noisy simulated signal; accepted demand is clipped by available capacity;
hidden rejected demand is only in the oracle table. Rate plans use independent inventory buckets
rather than a shared hotel capacity pool. Flight times are synthetic UTC slots, not flight schedules.
History generation does not use future travel outcomes, and the adapter/replay never reads oracle rows.
A real features adapter must still enforce point-in-time joins and avoid using post-cutoff outcomes.

## Simulator formulas
- Seasonal demand = base capacity * demand ratio * lead weight * seasonal * weekend * visible
  event * inverse price elasticity; use Poisson draws.
- Market quote = base quote * scarcity factor * exponential lead-time factor * visible event price.
- Supplier price = market quote * configured cost share.
- Cancellation and agent channel mix are binomial draws from confirmed units and accepted bookings.
- Sell-out caps bookings; requests over capacity are rejected and counted only in oracle.

## Replay
Offline replay merges event announcements, cancellation cohorts, bookings and snapshots by UTC
timestamp. Same-timestamp order: announcement, cancellation, booking, snapshot; stable sequence
tie break. A temporary SQLite index bounds memory; no real streaming service or live network needed.
This is a replay preview, not a real-time transport (Phase 8). CSV values are serialized strings.

## Reproducibility
NumPy RNG seed and library version recorded; gzip timestamps suppressed. Identical settings,
code, library versions and seed produce identical bytes (tested). Short --days runs are smoke
worlds with different starting dates, not guaranteed subsets of the full world. Manifest checksum
is integrity evidence, not authentication; signed provenance is a future production requirement.
CSV/Gzip selected as portable intermediate to avoid a heavy dependency on Phase 1; Parquet/DuckDB
planned for analytics when installed and benchmarked, with the same contracts.
