# ADR 0013 — Source-aware live provider polling, isolated from backtest

Status: accepted, Phase 10.1.

Choose documented PredictHQ event and Open-Meteo weather connectors rather than
scraped headlines, generated event records or fabricated confidence. Store
provider scope, local observed times, revisions, failure states and normalized
hashes in a small SQLite database. Poll from an explicit operator process with
bounded requests, credentials in environment, no redirects; API read-only.
Separate current Live signals tab from historical cutoff event watchlist and
from forecasts/optimizer; no live data flows into past labels or recommendations.

Open-Meteo demo requires non-commercial use, paid endpoint for commercial
pilot. PredictHQ requires token and subscription coverage; cannot validate
authenticated request without token. Weather live fetched successfully. Provider
data authenticity beyond TLS/provider assertion, calibrated event impact,
scheduled service infrastructure, commercial credentials/terms, role security,
concurrent worker orchestration and retention management are future pilot gates.
SQLite/local CLI minimizes new dependencies; managed storage and job scheduler
are alternatives when scale/availability requirements establish need.
