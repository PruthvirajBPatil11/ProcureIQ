# Phase 12 — Production engineering and secure local pilot

This phase hardens the service without changing the ML forecasts, opportunity
ranking, solver, historical replay or authorization boundary. It is **not**
a certification, a live supplier deployment or a publicly hosted service.
Follow the deployment gates in OPERATIONS_RUNBOOK.md before a real pilot.

## Run on Windows

Preserve your data, .env, .venv and .git. Stop the preceding server first.

```powershell
python -m pip install -e ".[dev]"
python -m pytest -v
procure-iq init-access
git check-ignore .private/credentials.json .private/access.json .env
procure-iq serve-live --secure --weather-mode demo
```

The init command creates .private/credentials.json (two randomly generated
password-like keys) and .private/access.json (only verifiers). It prints
paths and roles, never the keys. Do not run it again if the directory exists.
Open .private/credentials.json locally, not in Git or chat. Open
http://127.0.0.1:8000; the browser's built-in Basic authentication prompt
accepts username planner or viewer and the matching generated key as password.
The viewer can inspect and download existing drafts; the planner can also
generate new simulation drafts. The planner cannot authorize a supplier buy.
Use a separate private browser session to change roles; Basic auth credentials
may remain cached by the browser. Stop via Ctrl+C. The previous local loopback
demo remains available with serve-live --weather-mode demo (without --secure,
unless the process environment explicitly requires authentication).
The standard Uvicorn process is still read-only with respect to provider polling.

## Functional changes
- Explicit required mode fails startup for absent/malformed verifier file.
  Secure localhost Docker profile always requires access credentials.
- Secure auth uses generated 256-bit random credentials with SHA256 verifiers,
  compared with constant-time digest equality. This is NOT a general-purpose
  password hashing scheme; no user-selected passwords are accepted. Use a proper
  identity provider, MFA and per-user identities before public deployment.
- Client loopback restriction in unauthenticated mode. Auth covers dashboard,
  static assets, API and OpenAPI; /health and /ready are minimal public probes.
  The hosted Swagger/ReDoc pages are disabled in required mode (avoid third-party
  CDN scripts); API schema remains available to authenticated clients.
- Server-side role checks; UI disables generation for viewer. Maximum body
  is 4,096 bytes, checked both against header and streamed actual bytes;
  reject wrong content type, cross-origin POST, malformed lengths and
  oversized bodies. Existing request schemas still validate field types/ranges.
- Five plan attempts per 60 seconds in required mode; 20 failed auth challenges
  per 60 seconds before further invalid requests receive 429. Valid credentials
  remain usable. Single process sliding window, not distributed DDoS protection.
  Existing optimizer single-solve lock and 20 saved-run cap remain.
- Random request IDs, JSON audit event with UTC timestamp, known route template,
  method, role, HTTP status and latency; no token, query, body, arbitrary path
  or caller-supplied request ID in audit. Application warnings omit exception
  text. Launchers disable raw Uvicorn access logs and proxy header trust.
- /health reports process liveness; /ready returns 503 if verified ranking or
  configuration is unavailable or draft storage cannot actually be written.
  /metrics is planner-only in required mode, Prometheus text request counts
  by bounded route/status class plus duration count and sum. In-memory data
  resets on restart. Example scrape/alerts configuration is not deployed.
- Docker nonroot UID 10001, loopback published port, no capabilities, read-only
  root and input artifacts, writable named draft volume, explicit verifier
  secret only, temporary filesystem, memory/CPU/process limits. Provider worker
  stays outside the API container, with its own provider keys and writable
  local live journal. No key is embedded in built image or generated release.
- Linux Python 3.12 exact runtime version snapshot with all 26 resolved runtime
  packages. Not a wheel-hash lock, not a verified Windows lock; do not blindly
  change scikit-learn on an existing trained pickle. CI resolves pinned runtime,
  performs pip check, selected Ruff checks, regression tests, pip-audit,
  Docker build and secured HTTP smoke. CI fails on reported vulnerabilities;
  source scanning is not a guarantee of exploit absence.
- SQLite backup via database engine, validated against existing history audit
  and no overwrite. Restore is explicit operator action with processes stopped.
  Plan directories and dataset artifacts remain immutable/file-verifiable.

## Evidence
Local Linux tests: 275 unittest methods passed (16 new since Phase 11).
DOM logic smoke passed, including viewer UI restrictions. Verified local
SQLite backup preserved 17 batches and 112 stored observations; these are
local test data, not the user’s live PredictHQ count. All 26 runtime pins
matched installed versions, pip check and deployment YAML parsing passed.
Evidence: docs/evidence/phase_12_*.
A real loopback secured Uvicorn probe on full existing ranking artifacts
authenticated both roles and rejected missing credentials. 100 warm status
requests, four concurrent clients, all HTTP 200: cold readiness 4.281 s,
p50 255.859 ms, p95 333.876 ms, 16.04 requests/s. This is one small local
read-only benchmark, not an SLA, capacity estimate or public stress test.
The independent security tests cover actual secured plan creation and viewer
denial. Docker, remote CI, live vulnerability scanning and Windows pytest
remain unverified here. No external provider network traffic was generated by
the performance probe.

## Design references
OWASP REST security guidance:
https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html
Docker Compose secrets and service settings:
https://docs.docker.com/reference/compose-file/services/
pip-audit:
https://github.com/pypa/pip-audit
