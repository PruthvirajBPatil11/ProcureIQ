"""Reproducible supervised learning experiment using explicitly synthetic labels.

The archived 2026-12-20 calendar and 2024/25 passenger indices are static features.
Historical event records are retrospective (NOT information known then).
"""
import argparse
import csv
from datetime import date, timedelta
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_pinball_loss

from procure_iq.manager.forecast import (BOUNDS, FEATURES, PROVENANCE, QUANTILES,
                                        TARGETS, VERSION, features, quantiles)
from procure_iq.manager.ledger import CITIES
from procure_iq.manager.market import load_market, signal_context

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261223


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n", encoding="utf-8")


def export(model):
    trees = []
    for est in model.estimators_.ravel():
        t = est.tree_
        trees.append([[int(f),float(th),int(l),int(r),float(v)] for f,th,l,r,v in
                      zip(t.feature,t.threshold,t.children_left,t.children_right,t.value[:,0,0],strict=True)])
    return {"initial":float(model.init_.constant_[0,0]),"learning_rate":model.learning_rate,"trees":trees}


def build(market, out):
    rng = np.random.default_rng(SEED)
    market_hash, snapshot, tables = load_market(market, date.max)
    _, ci, ri = signal_context(market, date.fromisoformat(snapshot), "monthly")
    events = [r | {"markets":[r["city"]],"scope":r["geography_scope"]} for r in tables["event_calendar.csv"]]
    local_events = {c:[e for e in events if c in e["markets"]] for c in CITIES}
    out.mkdir(parents=True,exist_ok=True)
    rows = []; X = []; Y = []; splits = []
    start, stop = date(2024,1,1), date(2026,11,1)
    exact_days = {date.fromisoformat(e["start_date"]) for e in events if e["precision"]=="day"}
    for offset in range((stop-start).days):
        service = start + timedelta(days=offset)
        if offset % 4 and service not in exact_days: continue
        split = "train" if service < date(2026,1,1) else "validation" if service < date(2026,7,1) else "test"
        for dest in CITIES:
            scope = [("hotel",None,ci.get((dest,service.month)))]
            routes = [(o,v[service.month]) for (o,d),v in ri.items() if d==dest and service.month in v]
            routes.sort(key=lambda item:(-item[1][1],item[0]))
            scope += [("flight",o,i) for o,(i,_) in routes[:2]]
            for kind,origin,index in scope:
                if index is None: continue
                lead = int(rng.choice([0,2,5,7,14,21,30,45,60,90,120,180,270,365]))
                x = features(kind,origin,dest,service,lead,index,local_events[dest])
                # Explicit hypothesis, not an estimate from TBO. One unit is a room-night or seat.
                # A shared latent market shock creates correlation; independent noise avoids exact rules.
                flight, weekend, local, national, uncertain = x[0],x[5],x[8],x[9],x[10]
                shock = rng.normal()
                city_effect = 1 + (CITIES.index(dest)%5-2)*.065
                calendar_factor = 1 + .40*local+.16*national+.07*uncertain
                seasonal_factor = (index/100)**1.35
                lead_factor = 1.03 - .12*lead/365
                base = (25+5*flight)*city_effect*seasonal_factor*calendar_factor*lead_factor*(1+.12*weekend)
                gross = int(np.clip(round(base*np.exp(.21*shock+.16*rng.normal())),0,200))
                ratio = float(np.clip(1.32+.12*(seasonal_factor-1)+.13*local+.055*national+.025*uncertain+
                    .035*weekend-.045*lead/365+.095*shock+.055*rng.normal(),.4,2.6))
                cancel = float(np.clip(.115+.05*lead/365+.025*flight-.025*local-.025*shock+.029*rng.normal(),.005,.65))
                y = [gross,round(ratio,6),round(cancel,6)]
                rows.append([service.isoformat(),kind,origin or "",dest,split,*x,*y,"synthetic"])
                X.append(x);Y.append(y);splits.append(split)
    data = out/"synthetic_bookings.csv.gz"
    with data.open("wb") as f, gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0) as gz, io.TextIOWrapper(gz,encoding="utf-8",newline="") as t:
        w=csv.writer(t,lineterminator="\n");w.writerow(["service_date","product_type","origin","city","split",*FEATURES,*TARGETS,"label_provenance"]);w.writerows(rows)
    X,Y,splits=np.asarray(X,dtype=np.float32),np.asarray(Y),np.asarray(splits)
    train=splits=="train"
    models={}
    scores={}
    for j,target in enumerate(TARGETS):
        models[target]=[]
        for q in QUANTILES:
            reg=GradientBoostingRegressor(loss="quantile",alpha=q,n_estimators=65,max_depth=3,
                learning_rate=.08,min_samples_leaf=25,random_state=SEED)
            reg.fit(X[train],Y[train,j]);models[target].append(export(reg))
        print("trained",target,flush=True)
    for split in ("validation","test"):
        subset=splits==split
        predictions=[quantiles(models,x) for x in X[subset]]
        scores[split]={}
        for j,target in enumerate(TARGETS):
            pred=np.asarray([p[target] for p in predictions]); true=Y[subset,j]
            baseline=np.median(Y[train,j])
            scores[split][target]={"mae_p50":round(float(np.mean(np.abs(true-pred[:,1]))),6),
                "constant_train_median_mae":round(float(np.mean(np.abs(true-baseline))),6),
                "p10_p90_coverage":round(float(np.mean((true>=pred[:,0])&(true<=pred[:,2]))),6),
                "mean_pinball_loss":round(float(np.mean([mean_pinball_loss(true,pred[:,i],alpha=q) for i,q in enumerate(QUANTILES)])),6)}
    a={"version":VERSION,"features":list(FEATURES),"quantiles":list(QUANTILES),"models":models,
        "market_hash":market_hash,"provenance":PROVENANCE,"commercial_forecast_validated":False}
    write_json(out/"model.json",a)
    metrics={"seed":SEED,"training_library":"scikit-learn "+sklearn_version,
        "row_counts":{s:int(np.sum(splits==s)) for s in ("train","validation","test")},
        "date_ranges":{"train":["2024-01-01","2025-12-31"],"validation":["2026-01-01","2026-06-30"],"test":["2026-07-01","2026-10-31"]},
        "metrics":scores,"provenance":PROVENANCE,"commercial_forecast_validated":False,
        "limitations":["Synthetic labels only; observed calendar snapshot was assembled retrospectively.",
            "Chronological synthetic holdout is not real-world commercial or point-in-time backtesting.",
            "Marginal quantiles sorted; no joint calibration or actual festival uplift validation."]}
    write_json(out/"metrics.json",metrics)
    write_json(out/"manifest.json",{"version":VERSION,"market_hash":market_hash,"model_sha256":sha256((out/"model.json").read_bytes()).hexdigest(),
        "dataset_sha256":sha256(data.read_bytes()).hexdigest(),"metrics_sha256":sha256((out/"metrics.json").read_bytes()).hexdigest(),
        "provenance":PROVENANCE})
    print(json.dumps(metrics,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--market",type=Path,default=ROOT/"datasets/india_market_calendar/v1")
    parser.add_argument("--out",type=Path,default=ROOT/"datasets/manager_forecast/v1")
    args=parser.parse_args();build(args.market,args.out)
