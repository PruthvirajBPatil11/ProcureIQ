# Live provider feed — isolation, storage, API

## Fixed sources
PredictHQ HTTPS GET api.predicthq.com/v1/events/ with bearer token, country=IN,
within={radius}km@{lat},{lon}, active.gte/lte and active.tz Asia/Kolkata,
active state and explicit categories. Uses offset and bounded page size;
never follows the next URL. Duplicate IDs within the scope are collapsed;
conflicting duplicate payloads or missing/invalid records mark the batch partial.
Subscription overflow/remaining next page at cap is partial. Network failure
mid-pagination discards incomplete fetch and keeps previous stored snapshot.
Provider local rank and predicted attendance optional. Only active, country-
and category-compatible records with overlapping returned local dates are accepted.

Open-Meteo GET api.open-meteo.com/v1/forecast with explicit demo mode; paid
customer-api.open-meteo.com/v1/forecast with apikey only in commercial mode.
Weather uses daily weather_code, precipitation_sum, wind_gusts_10m_max;
forecast_days, timezone and units explicit. Array lengths, time offset, unit
strings, service date visibility and non-null values checked. Daily forecast
provider values are not observed weather or official warning.
Provider references: https://docs.predicthq.com/api/events/search-events
and https://open-meteo.com/en/docs. Attribution/terms in PHASE_10_1.md.

Credentials read only from shell env PREDICTHQ_TOKEN / OPEN_METEO_API_KEY.
No credential read by dashboard/browser API; no arbitrary provider URL accepted.
TLS verification through standard urllib, fixed endpoint, blocked redirects,
2 MB JSON size cap, bounded attempts and retry-after handling. HTTP status or
connection failures returned in sanitized strings; auth/429 defers later
scopes in same poll. Requests are sequential. Free/non-commercial mode explicit.

## Store
data/processed/events/live_feed.sqlite3, SQLite user_version=1.
- batches: immutable-in-application poll scope, retrieval time UTC, status,
  weather mode, error, rejection count, row count, digest.
- records: scoped provider source ID unique in batch, normalized JSON, SHA-256,
  first local observed timestamp. Same ID on later successful batch records new
  immutable observation (a revision). No raw HTTP bodies or tokens.
Each batch is an atomic short SQLite transaction, read-only GET opens consistent
snapshot. verify-live-feed audits all digests, source lineage, first-seen history
and SQLite integrity. Cached successful snapshot retention after unsuccessful
attempt avoids representing failures as clear skies/no events. Last successful
or partial results are not declared a complete catalogue. Defined stale age or
later unsuccessful attempt marks stale. No silent eviction or automatic retention;
provider contract/data-retention policy and disk monitoring required for pilot.
SHA-256 is integrity evidence, not signature or third-party authentication.

## API
GET /api/v1/live-events?city=Bengaluru&provider=all&offset=0&limit=25
City optional; provider all/weather/predicthq; limit 1..100, offset 0..10000.
Returns current/upcoming provider records with source refs, provider fields,
provider/market status, last attempt, last stored snapshot, retrieval/first-seen
times, stale and partial indicator, total/pagination. 404 unknown market, 409
database invalid, 422 invalid contract, 503 invalid config. No data => 200 with
not_initialized/no_successful_snapshot and empty record list. No network request
performed by API; no database creation by reads. live_feed_present on status
is file presence only. Expired records stay in audit history but are not displayed
in the upcoming view. Weather data credited to Open-Meteo CC BY 4.0.

Only local worker writes. API consumes trusted local path, same-origin/loopback.
No cross-tenant security, queue, or transactional commercial execution. Docker
definition prior data mount read-only, fetch on host and server reads existing DB;
container execution not tested. Not a historical backfill and not a forecast update.
