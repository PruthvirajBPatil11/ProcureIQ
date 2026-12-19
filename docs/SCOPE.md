
# Scope and assumptions
Input: configurable budget. Output target: playbook with hotel/flight allocations, expected profit,
downside estimate, stop-loss policy, buy-by dates, price ceilings and exit triggers.

Phase 0 implements only typed configuration, foundational contracts, registry, CLI, liveness,
tests and build/deploy definitions. Later phases implement the computational pipeline.

- Currency defaults to USD as a provisional configuration example from the brief; confirm with mentors.
- Per-product minimum lots, concentration cap, risk appetite, capital cost and planning horizon are
  editable assumptions, **not** official TBO terms.
- No TBO internal schema, inventory feed or historical transaction data is available.
- No inventory purchases will be executed by this prototype.
- Real production pilot requires supplier agreements, security/privacy compliance, data access,
  risk governance, financial validation and human approvals.
