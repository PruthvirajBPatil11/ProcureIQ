# Local pilot operations runbook

## Start / stop
1. Ensure data artifact generation and verification completed; preserve
   the live journal and its source credentials. Check git status and ignore
   rules for .env and .private. Never paste credential contents into support logs.
2. Generate access credentials once with procure-iq init-access. Store the
   generated plaintext keys in a password manager and restrict OS permissions
   to authorized users. On Windows review ACLs (POSIX file modes do not create
   a Windows ACL); protect the directory and any backups. The API reads the
   verifier at startup; it never needs plaintext credentials.
3. Start procure-iq serve-live --secure --weather-mode demo on the trusted
   laptop; demo weather is non-commercial only. Stop old dashboard first.
   Open localhost, use planner or viewer. Check /health and /ready.
   A liveness 200 with readiness 503 can mean missing or invalid artifacts or
   unwritable run storage; review /api/v1/status as authenticated planner.
4. Ctrl+C stops both local API and poll worker. No provider key is sent to API
   child. Access key change requires restart. Provider secrets are re-read by
   the independent worker as documented in Phase 10.1.

## Credential rotation
Stop the service. Create a new directory under .private:
```powershell
procure-iq init-access --directory .private/rotation-1
$env:PROCURE_IQ_ACCESS_FILE = "$PWD/.private/rotation-1/access.json"
procure-iq serve-live --secure --weather-mode demo
```
Use the new credentials and confirm the old keys no longer authenticate.
For Compose, update the secret file reference to the rotated verifier;
recreate the service. Retire old plaintext keys per your organization's policy.
If an API provider token was leaked, revoke it at the provider and replace .env,
not just the local access keys. Never share plaintext credential files or include
them in code, model manifests, Docker image, or audit log.

## Verified live feed backup / recovery
Prefer stopping the API and worker first to ensure a stable snapshot.
```powershell
procure-iq backup-live-feed --out data/backups/live-feed-01.sqlite3
procure-iq verify-live-feed --path data/backups/live-feed-01.sqlite3
```
Provide a new backup name each time. Backup uses SQLite's copy API and
verifies schema, file integrity, foreign keys and application record hashes.
Backups contain provider data, so obey license and retention terms and store
them securely outside Git. Encrypt storage/backup media as appropriate.
For restore: stop both processes; verify the chosen backup; preserve current
database and any journal files in a separate recovery directory without deleting
them; with SQLite closed and no pending journal, copy the verified backup to
data/processed/events/live_feed.sqlite3; run procure-iq verify-live-feed; restart
and compare batch counts. Never overwrite the current source while worker is
running. Verify existing plan/playbook and dataset manifests after restoring
their immutable folders, and keep private credential backups separate.

## Local monitoring
GET /health is liveness, GET /ready is a dependency and write probe; a 503
does not mean the process crashed. GET /metrics requires planner. An optional
Prometheus config and rule examples are under deploy/monitoring; select correct
local target, provision a separate secret through authorized tooling, and test
scraping and alerts. No persistent metrics backend is supplied or claimed to
be running. Request IDs correlate stdout JSON events. Collect logs in an
approved private retention system. Never log Authorization or request body.
A small bounded read benchmark (not a load guarantee) while the secured server
is running:
```powershell
python scripts/load_probe.py --credentials .private/credentials.json --requests 100 --concurrency 4
```
Run it only on your own trusted localhost. If 429, respect Retry-After; check
running optimizer lock and quotas. If persistent 409, preserve artifacts and
verify manifests; do not disable hash verification. If 503, inspect readiness
and resource pressure. Stop an existing duplicate polling process before relaunch.

## Docker (requires Docker Desktop or Docker Engine + Compose)
```powershell
procure-iq init-access
docker compose up --build
# in another terminal
docker compose ps
docker compose logs api
docker compose down
```
Skip init-access if already provisioned. Compose uses read-only bind-mounted
data and a writable named draft volume. It mounts only the verifier, not .env
or plaintext access credentials, and binds 127.0.0.1. On Linux check the nonroot
container UID can read the explicitly mounted verifier and artifacts. Do not
run with root privileges to fix it; use appropriate access permissions. To
update live signals run a separate host poller; the container does not have
permission to write the input journal. Never use docker compose down -v unless
you intentionally approved deleting saved simulation runs. Preserve and back
up the named run volume before image or schema updates. Roll back to the last
verified image/commit and matching artifacts, then check health, readiness and
authorization. These are operator instructions; Docker runtime and CI have not
been tested in the assistant environment.

## Gates before internet-facing or commercial deployment
- Target cloud/network ownership, commercial provider contracts, real
  operational dataset, storage access model, service identity and pilot scope
  approved. No public deployment or real purchase authorized.
- HTTPS at a trusted ingress, private network and no direct exposure of
  Uvicorn; real SSO/OIDC, MFA, individual identities and revocation, tenant
  authorization and proper managed secrets in place. Basic auth on this
  loopback proof of concept is not sufficient for internet-facing production.
- Shared/distributed rate limits, request timeouts and connection/body limits
  at ingress, non-bypassable service policy and resource isolation. Current
  global sliding window is intentionally single process; scale testing and
  distributed solver locks require design work.
- Audited clean rebuild on target platform; check locked runtime dependencies
  with pip-audit, scan image and base OS, pin base image digest and build tool
  chain, sign releases and monitor CVEs. A version snapshot alone is not a
  supply-chain security guarantee. CI and scans must succeed before release.
- Restore drills, encrypted backups, log retention, monitoring, incident
  escalation and alerts verified on target platform. Appropriate load/soak
  and real-browser QA, independent penetration testing, business validation,
  approval and privacy/licensing review all need evidence.
