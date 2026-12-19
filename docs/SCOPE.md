
# Scope and assumptions
Input: configurable budget. Output target: playbook with hotel/flight allocations, expected profit,
downside estimate, stop-loss policy, buy-by dates, price ceilings and exit triggers.

Phase 0 implemented typed core/configuration. Phase 1 implements local benchmark adapters and
synthetic history with checksums, visibility controls and replay preview. Later phases implement
forecasting, optimization and operational governance.

- Currency defaults to USD as a provisional configuration example from the brief; confirm with mentors.
- Per-product minimum lots, concentration cap, risk appetite, capital cost and planning horizon are
  editable assumptions, **not** official TBO terms.
- No TBO internal schema, inventory feed or historical transaction data is available.
- No inventory purchases will be executed by this prototype.
- Real production pilot requires supplier agreements, security/privacy compliance, data access,
  risk governance, financial validation and human approvals.

Phase 8 adds chronological simulated purchases, held exposures, mature-only settlements,
risk refresh and a run-latched freeze for new commitments. It never places orders or
assumes early release of prepaid inventory; real-time external event and supplier integration
remain future stages.

Phase 9 exposes the historical decision workflow via a local browser dashboard; it
supports budget/risk/cutoff simulation, ranked opportunity and forecast inspection,
review-only playbook export, and playback of saved historical journals. It does not
connect to inventory sellers or execute/refund/approve actual orders. Production
deployment and security controls are explicitly future gates.
