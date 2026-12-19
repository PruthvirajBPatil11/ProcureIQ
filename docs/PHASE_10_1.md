# Phase 10.1 — Real-world provider fetching

## What is actually implemented
- PredictHQ Events API v1: authenticated scheduled event search for the configured
  Indian destination markets (conferences, expos, concerts, festivals, performing arts,
  community, sports, public holidays, observances and academic events).
- Open-Meteo forecast API: recent daily forecasts for the same markets, with rain,
  maximum gust and WMO weather code. Explicit non-commercial demo or paid commercial mode.
- Local SQLite history: source-scoped IDs, atomic append-only batch inserts, UTC
  retrieval timestamps, earliest locally observed first-seen timestamps, normalized
  records, integrity digests, failure receipts and revisions. Raw responses and
  credentials are not persisted.
- Separate read-only API and Live signals dashboard: provider coverage, age, status,
  current records, manual read refresh, pagination. The worker performs network
  requests; API GET never calls the upstream provider.
- Foreground periodic polling (operator opts in); no background task or Windows
  scheduled job is installed automatically.

The live weather endpoint was actually exercised against Open-Meteo on
2026-12-19 UTC. All 15 configured markets returned 7 days each (105 current
weather records). One preliminary Bengaluru fetch yielded another 7 older
observations; audit verified 17 batches (16 successful weather, 1 PredictHQ skipped),
112 observations and 105 distinct scoped IDs. PredictHQ credentials were absent:
no authenticated event request was made and no actual concert/conference records
are claimed. Its request/normalization/paging/failure logic is tested with clearly
identified mocked provider responses. No fixture or old snapshot masquerades as current.

## Provider setup and terms
PredictHQ documentation: https://docs.predicthq.com/api/events/search-events
- Obtain a token in your own provider account with the required India/location/date
  and category coverage. Results outside plan scope may be empty without an error.
  Follow your subscription's terms, caching/retention and redistribution limits.
  No assumption of free or comprehensive coverage. Never paste your token into chat,
  a source file, GitHub or a terminal transcript.
- Send Authorization Bearer token to the fixed HTTPS endpoint, not from the browser.

Open-Meteo documentation: https://open-meteo.com/en/docs
- Demo mode is for educational/non-commercial use under the free API terms.
  For commercial deployment obtain a commercial plan/key and use commercial mode
  at customer-api.open-meteo.com. Do not use demo endpoint commercially.
- Weather data from Open-Meteo (CC BY 4.0); ProcureIQ normalized fields and
  applied illustrative review thresholds. Attribution and source docs are displayed.
  See https://open-meteo.com/en/terms and https://open-meteo.com/en/pricing.

## Run on Windows
Merge the cumulative release; preserve existing .git, .venv and data.

```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
# One real weather request, educational/non-commercial demo:
procure-iq fetch-live-events --city Bengaluru --providers weather --weather-mode demo
procure-iq live-feed-status --city Bengaluru
procure-iq verify-live-feed
```

Fetch all 15 configured markets (user-initiated; 15 initial weather requests):
```powershell
procure-iq fetch-live-events --providers weather --weather-mode demo
```

Save the PredictHQ token in a git-ignored .env in the project root (not .env.example):
```env
PREDICTHQ_TOKEN=your_actual_token
```
From the project root:
```powershell
git check-ignore .env
procure-iq fetch-live-events --city Bengaluru --providers predicthq
procure-iq live-feed-status --city Bengaluru --provider predicthq
```
The poller reads only the two supported credential keys from .env, including
Windows UTF-8 BOM support, without evaluating shell expressions or changing
process environment. An explicitly exported environment variable overrides its
file value, including an empty override. Remove a stale override in PowerShell
with Remove-Item Env:PREDICTHQ_TOKEN -ErrorAction SilentlyContinue.
Values are never printed or added to request arguments, receipts or UI.
The file is reread at each poll; make credential changes atomically between polls.
Add other cities via repeated --city or omit --city for all markets. An empty
authenticated event response is not proof no events exist; check plan coverage.
If weather is commercial, set OPEN_METEO_API_KEY in .env or process environment and
run --providers weather --weather-mode commercial.

For repeated polling (single operator process, Ctrl+C to stop):
```powershell
procure-iq fetch-live-events --city Bengaluru --providers weather predicthq --weather-mode demo --interval-minutes 60
```
This is a foreground loop, sleeping 60 minutes after a completed poll. It
does not install a scheduler or launch jobs on standard Uvicorn startup.

Optional unified local launch, which starts the loopback dashboard and one
separate polling process immediately and supervises both:
```powershell
procure-iq serve-live --weather-mode demo
```
Default: Bengaluru, both providers, 60 minutes between completed polls, port 8000.
Use --all-cities only after checking quota; --city can be repeated, --providers
can restrict network calls, --weather-mode commercial requires the paid key.
The API child does not receive provider credentials from the launcher.
Use one worker only; stop any existing poller/dashboard before starting this command.
Ctrl+C stops both; the local dashboard reads stored data, and its refresh button
never calls a provider. No persistent scheduling, global process lock or multi-host
worker coordination is installed. This is a local pilot launcher, not a service manager. For a managed
pilot, schedule a one-shot command from your OS/orchestrator with secret
injection, avoid overlapping jobs, pick frequency by provider quota, and use
monitoring/alerts. A one-shot poll returns 2 if any selected scope was partial,
skipped or failed. It retains successful results; failures are not zero demand.

In another terminal:
```powershell
python -m uvicorn procure_iq.api.main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000 → **Live signals**; select city/provider. Refresh
stored feed only reads SQLite. You do not need Phase 10 scout generation to
fetch live data; the historical Event intelligence tab remains separate.

## Design choices and parameters
| Setting | Default | Rationale |
|---|---:|---|
| Cities | 15 | Align with the existing synthetic destination catalogue; approximate configurable city centers, Goa represented by Panaji |
| Search radius | 35 km | Bounded metropolitan lookup, not validated event impact radius |
| Event horizon | 45 days | Matches previous planning lead horizon, including current IST date |
| Weather horizon | 7 days | Short practical forecast window, not 45-day weather prediction |
| Event page size / cap | 50 / 3 | Bound requests and memory; provider may limit coverage. Partial if capped before exhaustion |
| Connect/read socket timeout | 12 s | Bounded socket operation, not full request deadline |
| Attempts | 3 | Retry transient network/429/selected 5xx with exponential delay; respect Retry-After or defer long/date delays |
| Weather / event stale age | 12 h / 24 h | Explicit review freshness defaults, not provider SLA |
| Weather review | >=25 mm rain, >=50 km/h gust or WMO 95/96/99 | Illustrative review flags, not official weather alerts |
| Event review | local_rank >=60 | Provider relevance rank threshold, not confidence, causal demand lift or attendance measurement |
| Foreground schedule | 15–1440 min | Prevent tight polling; user chooses frequency by quota |

Both providers return assertions/forecasts. City scope is the query's market,
not a proof of venue within an exact city boundary (PredictHQ radial searches can
also return parent-area events). Date intervals are local IST service dates.
One provider ID may appear in multiple market scopes; per-market dedup uses
(provider,city,source_id), and history retains each observation. No cross-provider
entity resolution or verified cancellation by disappearance. Weather null values
are rejected, not zero-filled. Changes are recorded in each successful batch.

## Validation and remaining gates
SQLite audit checks hashes, record scope, counts, foreign keys, first-seen history.
It is an application append-only journal in a trusted local database, not a
signed/tamper-proof storage system. Latest snapshot per market/provider is read
without networking. Partial data and failed refreshes are shown explicitly;
previous snapshot is marked stale after a failed/skip attempt.
Source-backed event timestamps still need independent validation and sufficient
archived point-in-time history before fitting live event impact. Do not join
current provider facts into the Phase 3–8 historical models; their outputs and
plans are unchanged. The live pane is review-only. No supplier execution,
automatic ordering, production load testing, public API security or calibrated
causal weather/event effects. Prediction accuracy and commercial API credentials
remain pilot gates. Tests cover mocked PredictHQ and weather protocol, real
weather fetching, SQLite, independent API and actual payload UI logic. Full
browser visual QA, Windows pytest, hosted CI, commercial endpoints and Docker
runtime are not verified here. Database is git-ignored and not included in ZIP;
run commands to obtain fresh records. Timestamped weather evidence in docs is
historical proof of retrieval, not a current forecast.

## Windows verification update and test hotfix
User-reported Windows run: 237 passed, three failed during temporary SQLite
database deletion (WinError 32), nine subtests passed, one deprecation warning.
The SQLite connection context manager ends transactions but does not close the
connection. Three unit-test contexts now also use contextlib.closing. Runtime
store code already closes connections; no live database migration is necessary.
The user separately verified 15 successful weather batches, 105 observations,
and 105 distinct scoped source IDs. PredictHQ remained skipped without a token.
The user's corrected Windows run subsequently passed 240 tests and nine
subtests, with one deprecation warning in 43.94 s. The user's authenticated
PredictHQ Bengaluru fetch at 2026-12-19T12:58:07.582402Z returned 73 normalized
events, zero rejected, batch 21, status ok. Receipt was supplied by the user;
the token and source payload were not shared. The user did not authorize orders
or change forecasts. The automatic launcher and .env loading are a later
increment; local tests and smoke evidence are in docs/evidence/phase_10_1_auto_*,
with Windows verification of the new increment still pending.
