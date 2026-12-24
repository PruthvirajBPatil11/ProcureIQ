# Dataset and model catalog

The directory separates data inputs, model artifacts and validation references. Runtime state and newly generated replay reports belong in ignored `data/`, not here.

**Provenance matters:** the commercial history and mock supplier prices are synthetic. Real named hotels are illustrative catalog entries, not connected suppliers. Public passenger observations and calendar sources provide travel-market context; they are not TBO booking or payment records.

| Directory | Contents | Used for |
| --- | --- | --- |
| [`commercial_history/v1/`](commercial_history/v1/) | `products.csv`, `checkpoints.csv.gz`, `outcomes.csv.gz`, `manifest.json` | 79 product identities, 572,355 synthetic checkpoints and 81,765 service-date outcomes, 2024-01-01 to 2026-10-31 |
| [`hotel_catalog/v1/`](hotel_catalog/v1/) | `hotels.csv`, `manifest.json` | 45 named hotel examples across 15 cities |
| [`india_market_calendar/v1/`](india_market_calendar/v1/) | `cities.csv`, `event_calendar.csv`, city/route seasonality and airport/route observations, `sources.csv`, `manifest.json`, `seed.json` | 2024–2028 festival calendar, sourced tourism guidance, archived passenger data and market map context |
| [`india_market_calendar/v1/upstream/`](india_market_calendar/v1/upstream/) | Archived source subsets and license | Public market-data provenance |
| [`manager_forecast/v1/`](manager_forecast/v1/) | `synthetic_bookings.csv.gz`, `model.json`, `metrics.json`, `manifest.json` | Earlier forecasting implementation for controlled comparison |
| [`manager_forecast/v2/`](manager_forecast/v2/) | `model.json`, `metrics.json`, `manifest.json` | Current history-based ML inference and evaluation |
| [`validation/v1/`](validation/v1/) | `reference.json`, `manifest.json` | Shipped synthetic historical validation summary |

## Key input concepts

- **Searches and look-to-book:** interest and conversion signals. H2 uses historical product-specific profiles rather than inventing a live future booking snapshot.
- **Bookings, blocked requests and sell-outs:** synthetic accepted and rejected booking behavior; distinguish observed scarcity from present supplier capacity.
- **Prices and cancellations:** synthetic indicative quote values and full-cycle cancellation labels. They are not actual negotiated rates or future-cohort cancellations.
- **Calendar:** public festival/event context; source status and dates distinguish confirmed, fixed and estimated windows where applicable. Simulated historical event visibility is an assumption.
- **Seasonality:** archived public passenger indices are travel proxies, not hotel occupancy or TBO booking traffic. Retrospective indices are not direct point-in-time H2 training features.
- **Live events:** runtime provider snapshots are stored separately from these bundled datasets. They are optional, subject to coverage and freshness checks.

## Integrity checks

From the repository root in an installed Python 3.12 environment:

```bash
python scripts/market_calendar.py verify
python scripts/commercial_history.py verify
python scripts/verify_replay.py docs/evidence/h6_replay.json
```

Do not edit checksums or bypass archive verification. Keep `.gitattributes` in the project so Git preserves hash-verified artifact bytes across platforms.

See [commercial history](../docs/COMMERCIAL_HISTORY.md), [model design](../docs/ADVANCED_FORECASTING.md) and [historical replay](../docs/HISTORICAL_REPLAY.md) for further detail. Real commercial data should only be integrated with authorized access and an independently validated release process.
