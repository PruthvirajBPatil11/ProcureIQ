"""Static modeled tail-loss policy; operational liquidation belongs to replay."""
from decimal import Decimal

from procure_iq.core.config import AppConfig


def stop_loss_report(config: AppConfig, modeled_cvar: Decimal) -> dict:
    target = config.stop_loss_amount
    if modeled_cvar < 0 or modeled_cvar > target:
        raise ValueError("modeled CVaR outside stop-loss policy")
    return {"target": str(target), "modeled_cvar": str(modeled_cvar),
            "headroom": str(target - modeled_cvar), "within_modeled_limit": True,
            "live_stop_loss_enforced": False}


def freeze_reasons(realized_incremental: Decimal, projected_cvar: Decimal,
                   target: Decimal) -> tuple[str, ...]:
    """Latch-worthy breaches in replay; not a promise of a maximum realized loss."""
    if target < 0 or projected_cvar < 0:
        raise ValueError("negative risk input")
    reasons = []
    # A zero threshold should not freeze a flat, loss-free initial book.
    if realized_incremental < 0 and -realized_incremental >= target:
        reasons.append("realized_loss_limit")
    if projected_cvar > target:
        reasons.append("projected_cvar_breach")
    return tuple(reasons)
