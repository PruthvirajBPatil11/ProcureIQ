# Phase 3 — point-in-time feature contract

## Grain and source
A row is (product_id, service_date, observation timestamp / positive lead checkpoint). The
full Phase 1 730-day world has 126 hotel/flight product slots and six checkpoints; only the
five positive leads (45, 30, 14, 7, 3) become features. T-0 is completion/label availability,
not a forecast row. Feature generation verifies dataset identity, scans product/date groups in
service-date order, validates checkpoint continuity, and uses only the prefix ending at cutoff.
Output is generated atomically under data/processed/features-v1 (Git ignored).

## Feature families (see feature_manifest.json for the exact input column list)
| Family | Calculation / availability |
|---|---|
| Product | Type, city, rate plan, route, departure slot from static synthetic catalog; metadata IDs excluded |
| Calendar | Service month, weekday, weekend; sin/cos of day-of-year (leap-year aware) |
| Lead time | Days to service; previous observed checkpoint availability and interval; first interval missing |
| Booking pace | Accepted/cancelled at cutoff, cumulative counts, cancellation share, net change and accepted bookings per days between checkpoints |
| Search interest | Current and cumulative noisy searches; searches/accepted bookings (look-to-book); bookings/searches (conversion); raw count change vs prior checkpoint |
| Scarcity | Confirmed/capacity, remaining capacity, observed gross accepted/capacity (proxy, not latent D/C), sold-out flag |
| Price | Observable market/supplier quotes, spread, quote/base quote, relative prior checkpoint change |
| Events | Match same city/service window with known_at <= cutoff; count surges/disruptions, capped announced multipliers, modeled weather loss severity |
| Prior-year pace | Completed comparable service date 364 days earlier; same-lead confirmed, final confirmed, remaining net, ratio |
| Trailing history | Completed service-date count, mean final occupancy/quote, cumulative cancellation share in configurable 7/28-day windows relative to cutoff |

All trailing/history queries use completion timestamps strictly before cutoff. For source data
without history, emit null plus available flags/window counts; do not guess. Divide-by-zero outputs
null where ratio undefined. Rate plan/route/departure missingness is type-specific; no weather
confidence probability exists in source so confidence-available=false. Event strengths are
synthetic announced assumptions, not inferred real event impacts. Search growth compares raw
checkpoint counts (interval sizes differ); rate feature separately normalizes bookings by gap.

## Target contract (labels.csv.gz)
Label file joins features with stable row_id; target_available_at is represented by label_available_at
(final service-day observation). For a cutoff:
- future_accepted_bookings and future_cancellations: sums strictly after cutoff.
- remaining_net_confirmed: max(0, final confirmed - cutoff confirmed); **censored observable proxy**,
  not latent unconstrained demand.
- future_cancellation_share: future cancellations / (cutoff confirmed + future accepted bookings)
  (zero if no units exposed); aggregate cohort outcome, not individual probability.
- final_confirmed, final_market_quote, future weighted quote (weighted by future accepted bookings;
  missing when zero future bookings), future/final sold-out flags.
No oracle requested/rejected data is used as a feature or target. Oracle file is only checked as
part of Phase 1 manifest integrity. No real sale/refund ledger exists.

## Splits and leakage rules
Split by observation cutoff timestamps; label maturity must be strictly before next time boundary.
Default 90-day validation and 90-day test windows relative to dataset end. Purge rows whose labels
cross the training/validation or validation/test boundary. Example: a June decision with an outcome
on the July boundary cannot train a model evaluated starting July. Keep purged rows labeled, never
fit or tune on them. Test labels are held out until final evaluation. This is a static chronological
dataset, not the later walk-forward model training/evaluation loop.

Model inputs are exactly manifest.model_columns. Never use metadata (row_id, product_id,
service_date, observed_at, split, currency, provenance) or any labels. Categorical and numeric
lists provided; fit encoders/imputation/normalization on training only. No preprocessing or model
fitting in Phase 3. Prior-year availability varies due to limited history; preserve missing values.

## Outputs and reproducibility
- features.csv.gz: model inputs plus explicit metadata, no targets.
- labels.csv.gz: metadata and targets, separate physically.
- feature_manifest.json: source dataset ID, configuration hash, split dates, counts by lead,
  product and split, model-column allowlist, categorical/numeric columns, per-feature null counts,
  numeric ranges and both file SHA-256 hashes.
verify-features validates manifest and file checksums, not source authenticity. --deep also scans paired rows, verifies unique matching IDs, precise schema, counts and temporal split boundaries. Identical small
fixture generation has byte-for-byte reproducibility; full-world second generation not required.
A --days preview only emits final N service-date groups but still scans historical observations
so feature history is correct. Preview can lack train/validation rows; do not use it for models.
