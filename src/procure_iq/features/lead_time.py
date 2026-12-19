"""Checkpoint-distance features; no inference about missing initial interval length."""

from procure_iq.data.contracts import MarketObservation


def lead_features(current: MarketObservation, previous: MarketObservation | None) -> dict:
    gap = None if previous is None else previous.lead_days - current.lead_days
    if gap is not None and gap <= 0:
        raise ValueError("checkpoint order must advance chronologically")
    return {
        "lead_days": current.lead_days,
        "previous_checkpoint_available": previous is not None,
        "days_since_previous": gap,
    }
