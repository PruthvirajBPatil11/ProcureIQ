
# ADR 0002: Config-first policy
Status: accepted for Phase 0.
Reject unknown configuration keys, validate numerical domains and hash normalized configuration for
evidence. Config names select implementations through explicit registries; missing registrations
must fail, not silently fall back. Separate policy examples from business-approved assumptions.
