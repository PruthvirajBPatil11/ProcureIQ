"""Deterministic calendar features; no future market outcomes."""

from datetime import date
from calendar import isleap
from math import sin, cos, tau


def calendar_features(service_date: date) -> dict:
    days = 366 if isleap(service_date.year) else 365
    angle = tau * (service_date.timetuple().tm_yday - 1) / days
    return {
        "service_month": service_date.month,
        "service_weekday": service_date.weekday(),
        "service_is_weekend": service_date.weekday() >= 5,
        "service_doy_sin": round(sin(angle), 10), "service_doy_cos": round(cos(angle), 10),
    }
