"""Single-product economic benchmark, not a portfolio allocation."""
from decimal import Decimal, ROUND_HALF_UP
from statistics import NormalDist


def critical_ratio(cost: Decimal, price: Decimal, salvage: Decimal = Decimal(0)) -> Decimal:
    if not 0 <= salvage < cost < price:
        raise ValueError("require 0 <= salvage < cost < price")
    return (price - cost) / (price - salvage)


def normal_order(cost: Decimal, price: Decimal, mean: float, sd: float,
                 salvage: Decimal = Decimal(0)) -> int:
    if mean < 0 or sd <= 0:
        raise ValueError("invalid demand distribution")
    value = NormalDist(mean, sd).inv_cdf(float(critical_ratio(cost, price, salvage)))
    return max(0, int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP)))
