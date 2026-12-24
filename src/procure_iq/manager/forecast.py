"""Portable quantile trees for synthetic commercial targets; no pickle or runtime fitting."""
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

from .ledger import CITIES, LedgerError

VERSION = "manager-quantile-v1"
QUANTILES = (.1, .5, .9)
TARGETS = ("gross_units", "gross_price_ratio", "cancellation_share")
FEATURES = ("flight", "month_sin", "month_cos", "weekday_sin", "weekday_cos",
            "weekend", "passenger_index", "lead_days", "local_exact_event",
            "national_exact_event", "uncertain_event_window") + tuple(
                f"destination_{c}" for c in CITIES) + tuple(f"origin_{c}" for c in CITIES)
EXACT = {"published_schedule", "official_holiday_calendar", "fixed_date_rule"}
BOUNDS = {"gross_units": (0, 200), "gross_price_ratio": (.4, 2.6), "cancellation_share": (0, .95)}
PROVENANCE = "synthetic_booking_outcomes_with_public_calendar_and_passenger_proxy"


def features(kind, origin, city, service, lead, index, events):
    local = national = uncertain = 0
    for e in events:
        if city not in e["markets"] or not e["start_date"] <= service.isoformat() <= e["end_date"]:
            continue
        if e["precision"] == "day" and e["date_status"] in EXACT:
            if e["scope"] == "national_calendar":
                national = 1
            else:
                local = 1
        else:
            uncertain = 1
    m = 2 * math.pi * (service.month - 1) / 12
    w = 2 * math.pi * service.weekday() / 7
    return [float(x) for x in (kind == "flight", math.sin(m), math.cos(m), math.sin(w), math.cos(w),
            service.weekday() >= 5, index, max(0, min(365, lead)), local, national, uncertain,
            *(city == c for c in CITIES), *(origin == c for c in CITIES))]


def quantiles(models, x):
    """Evaluate the same raw additive tree predictions exported by sklearn."""
    x = np.asarray(x, dtype=np.float32).tolist()  # sklearn trees compare float32 features
    result = {}
    for target in TARGETS:
        vals = []
        for model in models[target]:
            v = model["initial"]
            for tree in model["trees"]:
                node = 0
                while tree[node][0] >= 0:
                    f, threshold, left, right, _ = tree[node]
                    node = left if x[f] <= threshold else right
                v += model["learning_rate"] * tree[node][4]
            vals.append(v)
        lo, hi = BOUNDS[target]
        result[target] = [round(max(lo, min(hi, v)), 6) for v in sorted(vals)]
    return result


def scenario_offer(offer, artifact, p, events):
    x = features(offer["product_type"], offer["origin"], offer["city"],
                 date.fromisoformat(offer["service_date"]), offer["lead_days"],
                 offer["proxy_index"], events)
    pred = quantiles(artifact["models"], x)
    # Common rank aligns weaker demand and prices with greater cancellations.
    # These are deliberately assumed stress scenarios, not a learned joint distribution.
    ranks = (np.arange(20) + .5) / 20
    def grid(target, reverse=False):
        q = ranks[::-1] if reverse else ranks
        a,b,c = pred[target]
        vals = np.interp(q, [.0,.1,.5,.9,1.], [a-(b-a)/4,a,b,c,c+(c-b)/4])
        return np.clip(vals, *BOUNDS[target])
    gross = grid("gross_units")
    canc = grid("cancellation_share", True)
    price = grid("gross_price_ratio")
    cost = offer["unit_cost_paise"]
    demands = [int(math.floor(n*(1-c))) for n,c in zip(gross,canc,strict=True)]
    prices = [int(cost*r)*(100-p["fees_pct"])//100 for r in price]
    # Keep the original simulator's two adverse policy stress cases. Synthetic
    # training doesn't establish tail frequencies, so do not replace severe
    # stress with optimistic quantile extrapolation. Use the smaller outcome.
    for i in (0,1):
        cancellation=max(float(canc[i]),p["scenario_cancellation_pct"][i]/100)
        stress_units=int(pred["gross_units"][1]*p["scenario_demand_factors_pct"][i]/100*(1-cancellation))
        stress_price=int(cost*pred["gross_price_ratio"][1]*p["scenario_price_factors_pct"][i]/100)*(100-p["fees_pct"])//100
        demands[i]=min(demands[i],stress_units)
        prices[i]=min(prices[i],stress_price)
    demands[0]=min(demands[0],demands[1])
    prices[0]=min(prices[0],prices[1])
    return offer | {"ask_paise":int(cost*pred["gross_price_ratio"][1]),
        "demand":demands, "net_prices":prices,
        "ml_forecast":{"quantiles":[10,50,90],"scenario_construction":"18 quantile ranks + 2 adverse policy stress cases", "gross_demand_units":pred["gross_units"],
            "gross_price_to_cost_ratio":pred["gross_price_ratio"],
            "gross_selling_price_paise":[int(cost*r) for r in pred["gross_price_ratio"]],
            "cancellation_share":pred["cancellation_share"],
            "features":{"local_exact_event":bool(x[8]),"national_exact_event":bool(x[9]),
                        "uncertain_event_window":bool(x[10]),"passenger_index":x[6],
                        "lead_days":int(x[7])}, "provenance":PROVENANCE}}


def load_forecast(root: Path, market_hash: str):
    """Verify provenance/data linkage and bounded tree graph before inference."""
    try:
        manifest_raw = (root/"manifest.json").read_bytes()
        if len(manifest_raw) > 100_000: raise ValueError()
        manifest = json.loads(manifest_raw)
        model_path = root/"model.json"
        if model_path.stat().st_size > 8_000_000: raise ValueError()
        raw = model_path.read_bytes()
        model_hash = sha256(raw).hexdigest()
        if manifest["model_sha256"] != model_hash or manifest["market_hash"] != market_hash:
            raise ValueError()
        a = json.loads(raw)
        if (a["version"] != VERSION or a["market_hash"] != market_hash or
            a["provenance"] != PROVENANCE or a["features"] != list(FEATURES) or
            a["quantiles"] != list(QUANTILES) or set(a["models"]) != set(TARGETS) or
            a["commercial_forecast_validated"] is not False):
            raise ValueError()
        for models in a["models"].values():
            if len(models) != 3: raise ValueError()
            for model in models:
                if not math.isfinite(model["initial"]) or not 0 < model["learning_rate"] <= 1 or not 1 <= len(model["trees"]) <= 200:
                    raise ValueError()
                for tree in model["trees"]:
                    if not 1 <= len(tree) <= 127: raise ValueError()
                    for i, (f,t,l,r,v) in enumerate(tree):
                        if type(f) is not int or not math.isfinite(t) or not math.isfinite(v): raise ValueError()
                        if f == -2:
                            if l != -1 or r != -1: raise ValueError()
                        elif not (0 <= f < len(FEATURES) and type(l) is type(r) is int and i < l < len(tree) and i < r < len(tree)):
                            raise ValueError()
        return model_hash, a
    except (OSError, KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise LedgerError(503, "ML forecast missing, invalid or incompatible with this market snapshot. Rebuild the model or select Simulation.") from None
