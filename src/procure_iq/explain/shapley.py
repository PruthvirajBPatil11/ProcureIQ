"""Exact grouped interventional Shapley values for the fitted prediction bundle."""

from math import comb
import numpy as np
import pandas as pd

from procure_iq.features.contracts import MODEL_COLUMNS
from procure_iq.forecast.data import normalize_inputs

GROUPS = {
    "market_identity": ("product_type", "city", "route", "rate_plan", "departure_hour"),
    "calendar_and_lead": ("service_month", "service_weekday", "service_is_weekend",
                          "service_doy_sin", "service_doy_cos", "lead_days",
                          "previous_checkpoint_available", "days_since_previous"),
    "inventory_and_bookings": ("capacity", "confirmed", "current_bookings", "current_cancellations",
                                "cumulative_bookings", "cumulative_cancellations",
                                "cancellation_share_so_far", "net_booking_change",
                                "booking_rate_per_day", "occupancy", "remaining_capacity",
                                "gross_bookings_capacity_ratio", "sold_out"),
    "search_activity": ("current_searches", "cumulative_searches", "look_to_book_ratio",
                        "booking_conversion_rate", "search_relative_change"),
    "market_quotes": ("market_quote", "supplier_quote", "quoted_spread", "quote_relative_base",
                      "quote_relative_change"),
    "announced_events": ("known_event_count", "scheduled_surge_count", "weather_disruption_count",
                         "announced_demand_multiplier", "announced_price_multiplier",
                         "modeled_weather_severity", "event_confidence_available"),
    "prior_year_comparison": ("comparison_available", "prior_year_same_lead_confirmed",
                              "prior_year_final_confirmed", "prior_year_remaining_net",
                              "pace_vs_prior_year_ratio"),
    "trailing_history": ("trailing_short_count", "trailing_short_final_occupancy",
                         "trailing_short_mean_final_quote", "trailing_short_cancellation_share",
                         "trailing_long_count", "trailing_long_final_occupancy",
                         "trailing_long_mean_final_quote", "trailing_long_cancellation_share"),
}
TARGETS = ("demand_p50", "price_p50", "cancellation_share")
METHOD = "exact_grouped_interventional_shapley_v1"
REFERENCE_COUNT = 4
MAX_ROWS = 32
PREDICTION_TOL = 1e-5
ADDITIVE_TOL = 1e-8


def check_groups():
    columns = [c for group in GROUPS.values() for c in group]
    if len(columns) != len(set(columns)) or set(columns) != set(MODEL_COLUMNS):
        raise ValueError("Shapley groups must partition approved model inputs")


def shapley_values(coalitions: np.ndarray, n: int) -> np.ndarray:
    """Every subset is evaluated. Weight = 1 / (n * choose(n-1, subset size))."""
    values = np.asarray(coalitions, dtype=float)
    if n < 1 or values.ndim != 2 or len(values) != 1 << n or not np.isfinite(values).all():
        raise ValueError("invalid coalition values")
    out = np.zeros((n, values.shape[1]))
    for i in range(n):
        bit = 1 << i
        for mask in range(1 << n):
            if not mask & bit:
                out[i] += (values[mask | bit] - values[mask]) / (n * comb(n-1, mask.bit_count()))
    if not np.allclose(values[0] + out.sum(axis=0), values[-1], atol=ADDITIVE_TOL, rtol=0):
        raise ValueError("Shapley additivity failed")
    return out


def explain(bundle, row: pd.DataFrame, references: pd.DataFrame):
    check_groups()
    if len(row) != 1 or not 1 <= len(references) <= REFERENCE_COUNT:
        raise ValueError("invalid explanation row/reference count")
    row = normalize_inputs(row).reset_index(drop=True)
    refs = normalize_inputs(references).reset_index(drop=True)
    groups = list(GROUPS)
    # One batch for all coalitions; replace whole feature groups together.
    hybrids = pd.concat([refs] * (1 << len(groups)), ignore_index=True)
    count = len(refs)
    mask_numbers = np.repeat(np.arange(1 << len(groups)), count)
    for i, name in enumerate(groups):
        active = (mask_numbers & (1 << i)) != 0
        for field in GROUPS[name]:
            hybrids.loc[active, field] = row[field].iloc[0]
    outputs = bundle.predict(hybrids).loc[:, list(TARGETS)].to_numpy(dtype=float)
    values = outputs.reshape(1 << len(groups), count, len(TARGETS)).mean(axis=1)
    contributions = shapley_values(values, len(groups))
    return {
        key: {"baseline": float(values[0, j]), "prediction": float(values[-1, j]),
              "contributions": {g: float(contributions[i, j]) for i, g in enumerate(groups)}}
        for j, key in enumerate(TARGETS)
    }
