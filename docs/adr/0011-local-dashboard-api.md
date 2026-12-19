# ADR 0011 — Same-origin local decision workspace

Status: accepted for Phase 9 synthetic demonstration.

## Context
The decision engine and verified artifact contracts already exist; a user-facing
workflow needs to reuse them without duplicating model logic. Real data and approval
authority do not exist. A separate frontend deployment and database would introduce
operational complexity before measurable need.

## Decision
Extend FastAPI with /api/v1 contracts, fixed workspace paths and verified
artifact read models. Bundle original responsive HTML/CSS/JS in the Python wheel.
A bounded POST invokes the original optimizer and playbook publisher; temporary
directories and atomic rename prevent exposing unfinished plans. Persist at most
20 new runs. Read existing historical replay journals via semantic reconstruction
and show them separately from estimates. Cache successfully verified local file
versions; restrict Host/origin and request sizes; bind to loopback.

## Alternatives
Separate React/Next.js service offers ecosystem advantages but is not needed for
this small interaction surface. A database/work queue is preferable when multiple
analysts, transactional orders, concurrent solves or durability requirements arrive.
Reusing demo JSON alone was rejected: the budget must affect actual optimization.

## Consequences
One Python process and no Node/remote frontend dependencies; easy local rehearsal.
Synchronous cold verification and MILP can take seconds, no multi-user guarantees.
Local filesystem is trusted; no signatures, login, roles or public production
deployment. Add monitored auth, storage, job scheduling and supplier approval
gates before real pilot. Browser visual QA remains pending.
