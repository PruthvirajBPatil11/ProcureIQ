# ADR 0014 — Secure local pilot, not public SaaS
Accept a generated per-role Basic key for a local secured pilot. Use random
256-bit secrets rather than human passwords, digest verifiers only in API,
explicit required mode, loopback-only no-auth demo and no public execution.
Avoid introducing a half-configured external identity service or TLS claims.
Separate API and poller credentials/storage boundaries; bounded HTTP middleware,
request telemetry, verified writable readiness, SQLite copy/verify backup.
Use environment-specific runtime version snapshot and failing CI audit/build
gates. Public deployment demands an identity provider, TLS and independent
security review, real contracts and validated business inputs. OPERATIONS_RUNBOOK
documents operational prerequisites.
