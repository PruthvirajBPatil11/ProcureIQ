"""H2 history-conditioned probabilistic models. No live booking snapshots or pickle."""
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

from .ledger import LedgerError

VERSION = "manager-history-quantile-v2"
PROVENANCE = "synthetic_H1_history_conditioned_forecast_not_live_TBO"
LEADS = (1, 7, 30, 90, 180, 365)
QUANTILES = (.1,.5,.9)
HISTORY_FIELDS = ("searches_cumulative","booked_cumulative","conversion","rejected_cumulative",
                  "cancellation_share","occupancy","sold_out","searches_per_day","bookings_per_day",
                  "retail_rupees","indicative_cost_rupees","available_units","capacity_units")
FEATURES = ("flight","month_sin","month_cos","weekday_sin","weekday_cos","lead_days",
            "local_exact_event","national_exact_event","uncertain_event_window")+HISTORY_FIELDS
REG_TARGETS = ("remaining_requests","final_retail_rupees","indicative_quote_rupees","cycle_cancellation_share")
BOUNDS = {"remaining_requests":(0,300),"final_retail_rupees":(1,100000),
          "indicative_quote_rupees":(1,100000),"cycle_cancellation_share":(0,1)}
WINDOW=28


def lead_bucket(days):
    return max((lead for lead in LEADS if lead<=days),default=0)


def product_id(offer):
    return offer["hotel"]["hotel_id"] if offer["product_type"]=="hotel" else f"flight-{offer['origin'].lower()}-{offer['city'].lower()}"


def feature_row(flight, service, lead, flags, history):
    m=2*math.pi*(service.month-1)/12
    w=2*math.pi*service.weekday()/7
    return [float(x) for x in (flight,math.sin(m),math.cos(m),math.sin(w),math.cos(w),lead,*flags,*history)]


def _raw(model,x):
    value=model["initial"]
    for tree in model["trees"]:
        i=0
        while tree[i][0]>=0:
            f,t,l,r,_=tree[i]
            i=l if x[f]<=t else r
        value+=tree[i][4]
    return value


def predict(artifact,x):
    result={}
    for key in REG_TARGETS:
        lo,hi=BOUNDS[key]
        result[key]=[round(max(lo,min(hi,v)),6) for v in sorted(_raw(m,x) for m in artifact["models"][key])]
    score=_raw(artifact["sold_out"],x)
    result["sold_out_probability"]=round(1/(1+math.exp(-max(-50,min(50,score)))),6)
    return result


def _validate_model(m):
    if not math.isfinite(m["initial"]) or not 1<=len(m["trees"])<=200:raise ValueError()
    for tree in m["trees"]:
        if not 1<=len(tree)<=127:raise ValueError()
        for i,(f,t,l,r,v) in enumerate(tree):
            if type(f) is not int or not all(math.isfinite(z) for z in (t,v)):raise ValueError()
            if f==-2:
                if l!=-1 or r!=-1:raise ValueError()
            elif not (0<=f<len(FEATURES) and type(l) is type(r) is int and i<l<len(tree) and i<r<len(tree)):raise ValueError()


def load_advanced(root:Path,market_hash,hotel_hash,today):
    """Fail closed on corrupt/wrong-catalog artifacts or forecasts from the future."""
    try:
        m=json.loads((root/"manifest.json").read_bytes())
        p=root/"model.json"
        if p.stat().st_size>15_000_000:raise ValueError()
        raw=p.read_bytes(); h=sha256(raw).hexdigest();a=json.loads(raw)
        if (m["model_sha256"]!=h or m["version"]!=VERSION or m["market_hash"]!=market_hash or m["hotel_hash"]!=hotel_hash or a["version"]!=VERSION or a["market_hash"]!=market_hash
            or a["hotel_hash"]!=hotel_hash or a["features"]!=list(FEATURES) or a["provenance"]!=PROVENANCE
            or a["quantiles"]!=list(QUANTILES) or set(a["models"])!=set(REG_TARGETS)
            or a["commercial_forecast_validated"] is not False or a["history_available_from"]>today.isoformat()
            or a["training_freeze"]>today.isoformat()):raise ValueError()
        for models in a["models"].values():
            if len(models)!=3:raise ValueError()
            for model in models:_validate_model(model)
        _validate_model(a["sold_out"])
        if len(a["profiles"])!=79:raise ValueError()
        for bylead in a["profiles"].values():
            if set(bylead)!=set(map(str,LEADS)):raise ValueError()
            for lead,v in bylead.items():
                if len(v["values"])!=len(HISTORY_FIELDS) or not all(math.isfinite(x) and x>=0 for x in v["values"]) or v["count"]!=WINDOW:raise ValueError()
                if date.fromisoformat(v["latest_observation"])>today:raise ValueError()
        return h,a
    except (OSError,ValueError,KeyError,TypeError,OverflowError,AttributeError):
        raise LedgerError(503,"H2 history forecast missing, invalid, stale-source or unavailable at this date. Select earlier ML or Simulation.") from None


def scenario_offer(offer,artifact,p,events,today):
    bucket=lead_bucket(offer["lead_days"])
    pid=product_id(offer)
    if bucket==0 or pid not in artifact["profiles"]:
        return None  # no matured training horizon / product: do not fabricate a forecast
    history=artifact["profiles"][pid][str(bucket)]
    service=date.fromisoformat(offer["service_date"])
    # Apply the same provisional synthetic calendar notice rule used for training.
    flags=[0,0,0]
    for e in events:
        if offer["city"] not in e["markets"] or not e["start_date"]<=service.isoformat()<=e["end_date"]:continue
        exact=e["precision"]=="day" and e["date_status"] in ("published_schedule","official_holiday_calendar","fixed_date_rule")
        k=1 if exact and e["scope"]=="national_calendar" else 0 if exact else 2
        if (date.fromisoformat(e["start_date"])-today).days<=(90,365,30)[k]:flags[k]=1
    x=feature_row(offer["product_type"]=="flight",service,bucket,flags,history["values"])
    pred=predict(artifact,x)
    return scenario_from_prediction(offer,pred,p,history,flags,bucket,today,pid)


def scenario_from_prediction(offer,pred,p,history,flags,bucket,today,pid):
    """Identical scenario transform for runtime and point-in-time replay."""
    ranks=(np.arange(20)+.5)/20
    def grid(k,reverse=False):
        a,b,c=pred[k]
        return np.interp(ranks[::-1] if reverse else ranks,[0,.1,.5,.9,1],[max(BOUNDS[k][0],a-(b-a)/4),a,b,c,min(BOUNDS[k][1],c+(c-b)/4)])
    canc=grid("cycle_cancellation_share",True)
    gross=grid("remaining_requests")
    retail=grid("final_retail_rupees")
    # A modeled indicative acquisition price, not a supplier offer or reservation.
    cost=int(round(pred["indicative_quote_rupees"][1]*100))
    quote=int(round(pred["final_retail_rupees"][1]*100))
    demands=[max(0,int(n*(1-c))) for n,c in zip(gross,canc,strict=True)]
    prices=[int(r*100)*(100-p["fees_pct"])//100 for r in retail]
    for i in (0,1):
        demands[i]=min(demands[i],int(pred["remaining_requests"][1]*p["scenario_demand_factors_pct"][i]/100*(1-max(float(canc[i]),p["scenario_cancellation_pct"][i]/100))))
        prices[i]=min(prices[i],quote*p["scenario_price_factors_pct"][i]*(100-p["fees_pct"])//10000)
    demands[0]=min(demands[0],demands[1]);prices[0]=min(prices[0],prices[1])
    return offer|{"unit_cost_paise":cost,"ask_paise":quote,"demand":demands,"net_prices":prices,
        "history_forecast":{"provenance":PROVENANCE,"product_id":pid,"lead_bucket_days":bucket,
            "history_observation_count":history["count"],"history_latest_observation":history["latest_observation"],
            "history_age_days":(today-date.fromisoformat(history["latest_observation"])).days,
            "history_profile":dict(zip(HISTORY_FIELDS,history["values"],strict=True)),
            "calendar_flags":flags,"quantiles":[10,50,90],"remaining_requests":pred["remaining_requests"],
            "final_retail_price_paise":[round(v*100) for v in pred["final_retail_rupees"]],
            "indicative_quote_paise":[round(v*100) for v in pred["indicative_quote_rupees"]],
            "cycle_cancellation_share":pred["cycle_cancellation_share"],"future_sold_out_probability":pred["sold_out_probability"],
            "commercial_forecast_validated":False,"live_booking_snapshot_used":False,
            "scenario_construction":"18 marginal quantile ranks + 2 adverse policy stresses; price and demand dependence assumed"}}
