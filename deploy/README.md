# Deployment readiness
Docker Compose is a secured loopback pilot profile (nonroot, read-only input
artifacts, writable draft volume, mounted access verifier). See
docs/OPERATIONS_RUNBOOK.md, including authentication, startup, backup,
rollback, performance probe and remaining production gates. Docker/Compose
runtime and hosted CI have not yet been verified in the assistant environment.
The separate provider worker runs locally, not in the API container.
Monitoring config examples are in monitoring/ (not an installed service).
Kubernetes and orchestration directories remain reserved placeholders.
