"""Retrospective comparison of H2, seasonal-naive and existing simulator.

The existing simulator uses today's archived public passenger indices; these
were not historically available at every test decision. This comparison is
retrospective, not a live-data replay or a procurement-policy backtest.
"""
import argparse
from datetime import date
from pathlib import Path
import json
import numpy as np

from train_advanced_forecast import ROOT, TEST_FREEZE, read_history, prepare, jwrite
from procure_iq.manager import advanced_forecast as h2
from procure_iq.manager.commercial_history import LEADS, digest
from procure_iq.manager.buying import load_policy, _stable_int
from procure_iq.manager.market import signal_context


def batch_raw(model, x):
    """Evaluate exported trees over a matrix, with scalar runtime parity."""
    result=np.full(len(x),model["initial"],dtype=np.float64)
    for nodes in model["trees"]:
        tree=np.array(nodes,dtype=np.float64)
        i=np.zeros(len(x),dtype=np.int64)
        for _ in range(len(nodes)):
            f=tree[i,0].astype(int)
            active=f>=0
            if not active.any():break
            a=np.flatnonzero(active)
            index=i[a]
            i[a]=np.where(x[a,f[a]]<=tree[index,1],tree[index,2],tree[index,3]).astype(int)
        else:raise ValueError("Tree depth")
        result+=tree[i,4]
    return result


def median(artifact,x,target):
    lo,hi=h2.BOUNDS[target]
    return np.clip(np.median(np.column_stack([batch_raw(m,x) for m in artifact["models"][target]]),axis=1),lo,hi)


def run(history,model,out):
    manifest,products,days,A,F,Y=read_history(history)
    X,y,cut,mature,kind,leads,rolling,_=prepare(products,days,A,F,Y)
    m=json.loads((model/"manifest.json").read_text())
    if m["h1_file_sha256"]!=manifest["sha256"] or m["model_sha256"]!=digest(model/"model.json"):raise ValueError("Model/source mismatch")
    _,a=h2.load_advanced(model,m["market_hash"],m["hotel_hash"],date.max)
    p,_=load_policy(ROOT/"configs/manager_buying.json")
    ctx,ci,ri=signal_context(ROOT/"datasets/india_market_calendar/v1",date(2026,12,23),"yearly")
    if ctx["dataset_hash"]!=m["market_hash"]:raise ValueError("Market mismatch")
    mask=cut>=TEST_FREEZE.toordinal()
    x=X[mask];true=y[mask]
    demand=median(a,x,"remaining_requests");cancel=median(a,x,"cycle_cancellation_share")
    for i in np.linspace(0,len(x)-1,12,dtype=int):
        r=h2.predict(a,x[i])
        assert abs(r["remaining_requests"][1]-demand[i])<1e-5
        assert abs(r["cycle_cancellation_share"][1]-cancel[i])<1e-5
    seasonal=[];sim=[];fallback=0;matched=0
    index=0
    for d in range(h2.WINDOW,len(days),3):
        day=days[d]
        for j,lead in enumerate(LEADS[:-1]):
            stop=max(0,d-lead)
            # Same service season in previous year +/- 14 days, strictly
            # limited to labels matured by the target decision.
            center=d-365
            prior=Y[max(0,center-14):max(0,min(stop,center+15)),:,j]
            for i,product in enumerate(products):
                if mask[index]:
                    if len(prior):seasonal.append(float(prior[:,i,0].mean()))
                    else:seasonal.append(float(rolling[index,0]));fallback+=1
                    kind_=product["product_type"];origin=product["origin"];city=product["city"]
                    idx=ci.get((city,day.month)) if kind_=="hotel" else ri.get((origin,city),{}).get(day.month,(None,))[0]
                    if idx is None:
                        sim.append(float("nan"))
                    else:
                        group=f"{kind_}|{origin}|{city}|{day.isoformat()}"
                        factor=max(p["proxy_clamp_pct"][0],min(p["proxy_clamp_pct"][1],round(idx)))
                        base=_stable_int(group+"units",*p["base_addressable_units"])*factor//100
                        spread=min(p["lead_spread_max_pct"],lead//30*p["lead_spread_pct_per_30_days"])
                        vals=[base*max(0,df-spread if df<100 else df+spread)*(100-c)//10000
                              for df,c in zip(p["scenario_demand_factors_pct"],p["scenario_cancellation_pct"],strict=True)]
                        sim.append(float(np.median(vals)));matched+=1
                index+=1
    assert index==len(X) and len(sim)==len(demand)
    seasonal=np.asarray(seasonal);sim=np.asarray(sim); valid=np.isfinite(sim)
    # The legacy simulation produces net demand, not gross requests. Compare
    # to a common remaining-request count times full-cycle cancellation proxy.
    net=true[:,0]*(1-true[:,3]);pred_net=demand*(1-cancel)
    def mae(a,b):return round(float(np.mean(abs(a-b))),6)
    report={"model_sha256":m["model_sha256"],"h1_file_sha256":m["h1_file_sha256"],
            "test_rows":len(x),"seasonal_fallback_rows":fallback,"simulator_matched_rows":matched,
            "gross_remaining_request_mae":{"h2":mae(demand,true[:,0]),"seasonal_mature_naive":mae(seasonal,true[:,0])},
            "net_remaining_request_proxy_mae":{"h2":mae(pred_net[valid],net[valid]),"original_simulator":mae(sim[valid],net[valid])},
            "by_type_and_lead":{},
            "limitations":["Retrospective archived passenger index was not historically available. Simulator formula reproduced at every matched H1 product/lead, not restricted to UI selected dates.",
                           "Net proxy uses final full-cycle cancellation fraction (not realized future-cohort net demand); model median product vs median of original scenarios.",
                           "No portfolio P&L comparison, real commercial validation, or test-set tuning."]}
    for k,label in [(0,"hotel"),(1,"flight")]:
        for lead in h2.LEADS:
            s=(kind[mask]==k)&(leads[mask]==lead);v=s&valid
            if s.any():
                report["by_type_and_lead"][f"{label}:{lead}"]={"rows":int(s.sum()),"h2_gross_mae":mae(demand[s],true[s,0]),
                    "seasonal_gross_mae":mae(seasonal[s],true[s,0]),"simulator_rows":int(v.sum()),
                    "h2_net_proxy_mae":mae(pred_net[v],net[v]) if v.any() else None,"simulator_net_proxy_mae":mae(sim[v],net[v]) if v.any() else None}
    jwrite(out,report)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--history",type=Path,default=ROOT/"datasets/commercial_history/v1")
    parser.add_argument("--model",type=Path,default=ROOT/"datasets/manager_forecast/v2")
    parser.add_argument("--out",type=Path,default=ROOT/"docs/evidence/h2_baseline_comparison.json")
    opts=parser.parse_args();run(opts.history,opts.model,opts.out)
