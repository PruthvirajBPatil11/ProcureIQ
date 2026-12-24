# H1 — Synthetic commercial history

## Purpose

We have built a synthetic commercial history specifically addressing the missing search, booking, sold-out, look-to-book, price, capacity, cancellation and supplier quote signals in the clean platform. This does not replace the earlier ML training bundle. Stage H2 will train models using these new observations.

Source names/market proxies are real archived public context: 45 property identities, passenger indices based on 2024–25 observations, and the curated 2024–28 calendar. No private bookings, supplier prices, customer search logs, availability or contract records were supplied. Every commercial record is labeled `synthetic_commercial_history_not_tbo`.

## Data layout

`datasets/commercial_history/v1/` contains:

| File | Grain | Purpose |
|---|---|---|
| products.csv | one property or directed route | 45 named hotel identities and union of top two inbound routes per city/month, synthetic supplier IDs and unit type |
| checkpoints.csv.gz | one product × daily service date × observation checkpoint | known-to-simulator search/booking activity, price quotes, remaining stock, cancellations and event flags |
| outcomes.csv.gz | one product × service date | final outcomes, label available the following day; only for creating labels/evaluation |
| manifest.json | dataset | dates, versions, seed, source and output SHA-256, counts, provenance and assumptions |
| events_sample.csv.gz and sidecar | individual anonymous event | one service-day sample, all products; full generator provided |

Historical service dates: Jan 1 2024 through Oct 31 2026, daily. Each product/date has seven observation checkpoints at 365, 180, 90, 30, 7, 1 and 0 days before service. The first checkpoint starts empty. The subsequent six rows contain counts over **non-overlapping intervals ending at the observation time**. These are not daily search-observation snapshots; they are daily service dates with a practical booking-curve sampling grid. Search-level export expands interval counts into individual timestamped events. All synthetic timestamps in event export use UTC and occur before the end of the checkpoint interval.

Each booking consumes a seat or a room-night; no multi-room, multi-night or round-trip itinerary assumptions. Products are scoped to a daily allotment, not all the property's physical rooms or all seats on the route. Vendor A and B are two mock quotes to the same remaining pool; never add their quantities. Quotes are indicative, valid for the observation day only. Actual price and availability can change and require future adapter revalidation. Integer money values are paise; retain INR throughout.

## Commercial contract and validation

- `as_of_date`, `interval_start_date`, `interval_days`, `service_date`, `lead_days`: a checkpoint records completed interval activity and today's price/quote snapshot, not later labels.
- `searches_interval` = shopping attempts, not unique customers. `booking_requests_interval` = successful bookings + capacity-rejected intent, and cannot exceed searches.
- `booked_interval` + `rejected_interval` reconcile to requests. A capacity rejection indicates observed synthetic booking intent; real sold-out logs may hide demand and not observe all attempts.
- `opening_confirmed - cancelled_interval + booked_interval = confirmed_units`; `remaining_units = capacity_units - confirmed_units`. Cancellations release inventory and never exceed opening confirmed stock. Stock is not allowed to go negative.
- `sold_out` flags zero remaining inventory at the checkpoint; `ever_sold_out` is true where zero remaining or capacity rejection occurred.
- Cumulative search, booked, cancel and rejected columns reconcile from intervals. `look_to_book_ratio` = cumulative searches / cumulative confirmed booking events (gross, not net of cancellations). Empty if no booked events; lower ratio generally means more conversions. No division by zero or missing-as-zero label.
- `interval_retail_price_paise` is the previous checkpoint's offered price; `retail_price_paise` is the current offered quote. Both are synthetic. Cancellations and bookings use the previous interval price assumption.
- Two mock supplier unit costs and available quantities at each checkpoint; each quantity ≤ remaining inventory. Quantity zero means not bookable even if indicative cost is present.
- `local_event_known`, `national_event_known`, `estimated_window_known` are synthetic reconstructed visibility flags based on an assumed notice period (90, 365, 30 days respectively before source window starts). Public calendar snapshot was compiled in Dec 2026; historical publication times are not reconstructed and these flags are NOT evidence of historical live signal availability.
- Outcomes include totals, final confirmed quantity, rejections and final retail quote; `label_available_date` is service date plus one day. H2 must exclude outcomes and any future checkpoint when computing decision-time features. Train/validation/test dates are chronological by **service date**; H2 must additionally enforce label-availability time/purge for decision-time backtesting.

## How generated

Seed 20261223. Synthetic baseline demand starts near 30 room-nights per hotel/date or 40 seats per route/date before product effects, historical static passenger-index factors, shared city/day Gaussian lognormal shock, weekend adjustment, hypothetical calendar effects and stochastic product capacity. Searches follow a Poisson count and requests follow a binomial conversion model; offered retail price influences synthetic conversion via an assumed -0.8 relative-price elasticity. Booking pace allocated over six lead intervals via weights 6%, 10%, 24%, 32%, 18%, 10%. These numbers are explicit design assumptions, NOT fitted TBO commercial data. The pooled synthetic demand across three hotels represents property-specific synthetic histories; existing manager choice-group restrictions remain in place until later optimizer upgrades.

A search attempt may produce a booking or capacity rejection; cancellations apply to active bookings from earlier intervals. The event exporter assigns timestamped, unique synthetic search and booking identifiers, links cancellations to active earlier bookings and reconciles exact activity/stock for every interval. Event export is reconstructed from aggregates, not independent raw historical observations. It processes streaming in bounded memory and writes gzipped CSV with SHA-256 manifest. The full-data patch includes a sample; for the local-generator patch, generate the sample locally following docs/H1_LOCAL_GENERATOR.md. Full output can be large, so use date filters for model development.

## Windows run

Merge the patch into the current clean folder. No Docker/state changes; existing model and simulation work as before.

```powershell
cd E:\ProcureIQ-Clean
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python scripts/commercial_history.py build # only if using the local-generator patch
python scripts/commercial_history.py verify
```

The full-data patch includes the generated dataset; the local-generator patch recreates it with the same generator and seed. Expand the whole individual event history (writes to ignored local data, can take several minutes and significant disk space):

```powershell
python scripts/commercial_history.py events --out data/commercial_history/events_full.csv.gz
```

Or generate a small January 2026 service-date subset:

```powershell
python scripts/commercial_history.py events --start 2026-01-01 --end 2026-01-07 --out data/commercial_history/events_week.csv.gz
```

Use 7-Zip or Python gzip to inspect the CSV. The default generated history is read-only; build a new deterministic experiment without overwriting it:

```powershell
python scripts/commercial_history.py build --out data/commercial_history/rebuilt-v1
python scripts/commercial_history.py verify --dataset data/commercial_history/rebuilt-v1
```

The build and verifier refuse corrupt or invalid data; event expansion verifies dataset hashes/stock/counts before export and reconciles individual event totals. No user-specific/customer identifiers, actual commercial commitments, supplier booking or price changes. No new API keys or runtime dependencies.

See `docs/HACKATHON_COMPLETION_PLAN.md` for subsequent stages. 

## Execution evidence

Full-size dataset generated: 79 products, 572,355 checkpoints, 81,765 final outcomes; 19,654,903 searches, 2,633,914 bookings, 156,726 cancellations, 154,649 capacity-rejected requests, and 39,855 sold-out checkpoints. Full aggregate verifier passed. The included sample (service date 2026-01-01, all 79 products) comprises 25,927 reconciled search, booking and cancellation event rows. Full event expansion is available via the CLI; the complete ~22.45 million individual events have not been exported in this workspace. The full 69-test regression suite passed. Docker runtime and real supplier integration were not tested.

Evidence: `docs/evidence/h1_commercial_verified.json`, `docs/evidence/h1_events_sample.json`, `docs/evidence/h1_tests.txt`.
