
# ADR 0001: Modular monolith, typed boundaries
Status: accepted for Phase 0.
Use one Python service with domain contracts, registries and reusable adapters. This reduces
integration overhead while preserving clean separation for later scaling. Avoid premature
Kafka/Kubernetes deployments; revisit at measured bottlenecks. Pydantic validates configuration
and financial boundary types. Decimal avoids binary floating point at money boundaries; solver
unit/rounding policy must be documented in Phase 6.
