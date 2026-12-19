"""Economic materiality, feasibility and risk gates; not hypothesis testing."""
from dataclasses import dataclass
from decimal import Decimal

from procure_iq.opportunity.settings import OpportunitySettings


@dataclass(frozen=True, slots=True)
class ScreeningMetrics:
    expected_incremental_profit: Decimal
    expected_incremental_roi: Decimal
    median_sell_through: Decimal
    loss_weight: Decimal
    risk_adjusted_roi: Decimal


def significance_reasons(metrics: ScreeningMetrics, cancellation_share: Decimal,
                         settings: OpportunitySettings) -> tuple[str, ...]:
    reasons = []
    if metrics.expected_incremental_profit < settings.min_expected_incremental_profit:
        reasons.append("profit_below_hurdle")
    if metrics.expected_incremental_roi < settings.min_expected_incremental_roi:
        reasons.append("roi_below_hurdle")
    if metrics.median_sell_through < settings.min_median_sell_through:
        reasons.append("median_sell_through_below_hurdle")
    if metrics.loss_weight > settings.max_loss_weight:
        reasons.append("loss_weight_above_limit")
    if cancellation_share > settings.max_predicted_cancellation_share:
        reasons.append("cancellation_share_above_limit")
    if metrics.risk_adjusted_roi <= settings.min_risk_adjusted_roi:
        reasons.append("risk_adjusted_roi_below_hurdle")
    return tuple(reasons)
