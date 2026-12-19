"""Feature construction from a strictly observed prefix, and labels from a separate suffix."""

from collections.abc import Sequence
from decimal import Decimal

from procure_iq.data.contracts import InventoryItem, MarketEvent, MarketObservation
from procure_iq.features.calendar import calendar_features
from procure_iq.features.contracts import FeatureRow, LabelRow, Split
from procure_iq.features.events import event_features
from procure_iq.features.history import CompletedHistory
from procure_iq.features.lead_time import lead_features
from procure_iq.features.pace import pace_features, safe_ratio
from procure_iq.features.scarcity import scarcity_features
from procure_iq.features.settings import FeatureSettings


def build_feature(
    item: InventoryItem, prefix: Sequence[MarketObservation], history: CompletedHistory,
    city_events: Sequence[MarketEvent], event_cap: float, settings: FeatureSettings, split: Split,
) -> FeatureRow:
    if not prefix:
        raise ValueError("missing observed prefix")
    current = prefix[-1]
    if any(r.product_id != current.product_id or r.stay_date != current.stay_date
           or r.observed_at > current.observed_at for r in prefix):
        raise ValueError("invalid point-in-time feature prefix")
    if item.product_id != current.product_id or item.product_type != current.product_type:
        raise ValueError("catalog product mismatch")
    previous = prefix[-2] if len(prefix) > 1 else None
    pace = pace_features(prefix)
    short, long = settings.rolling_windows_days
    return FeatureRow(
        row_id=f"{current.product_id}:{current.stay_date}:{current.lead_days}",
        product_id=current.product_id, service_date=current.stay_date,
        observed_at=current.observed_at, split=split, currency=item.currency,
        product_type=item.product_type.value, city=item.city, route=item.route,
        rate_plan=item.rate_plan, departure_hour=item.departure_hour,
        **calendar_features(current.stay_date), **lead_features(current, previous),
        **pace, **scarcity_features(item, current, previous, pace["cumulative_bookings"]),
        **event_features(current, city_events, event_cap),
        **history.comparable(current, settings.comparison_lag_days),
        **history.trailing(current.observed_at, short, "short"),
        **history.trailing(current.observed_at, long, "long"),
    )


def build_label(current: MarketObservation, suffix: Sequence[MarketObservation], split: Split) -> LabelRow:
    if not suffix or suffix[-1].lead_days != 0:
        raise ValueError("labels require a completed suffix")
    if any(r.product_id != current.product_id or r.stay_date != current.stay_date
           or r.observed_at <= current.observed_at for r in suffix):
        raise ValueError("invalid label suffix")
    final = suffix[-1]
    gross = sum(r.bookings for r in suffix)
    cancelled = sum(r.cancellations for r in suffix)
    quote_sum = sum((r.market_price * r.bookings for r in suffix), Decimal(0))
    if current.confirmed + gross - cancelled != final.confirmed:
        raise ValueError("label reconciliation mismatch")
    return LabelRow(
        row_id=f"{current.product_id}:{current.stay_date}:{current.lead_days}",
        product_id=current.product_id, service_date=current.stay_date,
        observed_at=current.observed_at, label_available_at=final.observed_at, split=split,
        remaining_net_confirmed=max(0, final.confirmed - current.confirmed),
        future_accepted_bookings=gross, future_cancellations=cancelled,
        future_cancellation_share=safe_ratio(cancelled, current.confirmed + gross) or 0.0,
        final_confirmed=final.confirmed, final_market_quote=float(final.market_price),
        future_weighted_market_quote=round(float(quote_sum / gross),10) if gross else None,
        future_sold_out=any(r.sold_out_flag for r in suffix),
        final_sold_out=final.sold_out_flag,
    )
