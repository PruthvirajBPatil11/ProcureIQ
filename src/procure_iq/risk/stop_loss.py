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
