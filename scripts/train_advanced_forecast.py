"""Train and evaluate H2 on H1 checkpoints using decision-time purged folds.

Historical commercial inputs are synthetic; public archived passenger data is
not a historically available feature because known_at is Dec 2026.
"""
import argparse
from datetime import date,timedelta
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import HistGradientBoostingRegressor,HistGradientBoostingClassifier
from sklearn.metrics import mean_pinball_loss, average_precision_score, brier_score_loss

from procure_iq.manager import advanced_forecast as h2
from procure_iq.manager.history_arrays import read_history
from procure_iq.manager.commercial_history import digest,LEADS
from procure_iq.manager.buying import _stable_int,load_policy
from procure_iq.manager.market import signal_context,load_market
from procure_iq.manager.hotels import load_hotels

ROOT=Path(__file__).resolve().parents[1]
SEED=20261223
VAL_FREEZE=date(2024,4,1)
TEST_FREEZE=date(2025,7,1)
VAL_END=date(2024,7,1)


def jwrite(p,obj):p.write_text(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n",encoding="utf-8")


def export(m):
    trees=[]
    for stage in m._predictors:
        t=stage[0].nodes
        trees.append([[-2,0.,-1,-1,float(n["value"])] if n["is_leaf"] else
                      [int(n["feature_idx"]),float(n["num_threshold"]),int(n["left"]),int(n["right"]),float(n["value"])] for n in t])
    return {"initial":float(m._baseline_prediction.ravel()[0]),"trees":trees}



def prepare(products,days,A,F,Y,stride=3):
    # Prior 28 same-lead observations only. At fixed lead, earlier service
    # dates imply strictly earlier observation dates. No target snapshot.
    cum=np.concatenate([np.zeros((1,*A.shape[1:]),dtype=np.float64),np.cumsum(A,axis=0,dtype=np.float64)])
    histories=(cum[h2.WINDOW:]-cum[:-h2.WINDOW])/h2.WINDOW
    X=[];targets=[];decision=[];maturity=[];kind=[];leadlist=[];baseline=[]
    for d in range(h2.WINDOW,len(days),stride):
        service=days[d]
        for j,lead in enumerate(LEADS[:-1]):
            cut=service-timedelta(days=lead);mature=service+timedelta(days=1)
            # Prior matured target averages, not prior checkpoint labels that
            # were not yet realized. NaN for no prior mature history.
            stop=max(0,d-lead)
            prior=Y[max(0,stop-28):stop,:,j]
            naive=prior.mean(axis=0) if len(prior) else np.full((len(products),5),np.nan)
            for i,p in enumerate(products):
                X.append(h2.feature_row(p["product_type"]=="flight",service,lead,F[d,i,j],histories[d-h2.WINDOW,i,j]))
                targets.append(Y[d,i,j]);decision.append(cut.toordinal());maturity.append(mature.toordinal())
                kind.append(int(p["product_type"]=="flight"));leadlist.append(lead);baseline.append(naive[i])
    return (np.asarray(X,np.float64),np.asarray(targets),np.asarray(decision),np.asarray(maturity),np.asarray(kind),np.asarray(leadlist),np.asarray(baseline),histories)


def fit(X,Y,mask):
    models={};exports={}
    for j,k in enumerate(h2.REG_TARGETS):
        regs=[];ee=[]
        for q in h2.QUANTILES:
            model=HistGradientBoostingRegressor(loss="quantile",quantile=q,max_iter=65,max_leaf_nodes=15,
                learning_rate=.08,min_samples_leaf=35,l2_regularization=.2,early_stopping=False,random_state=SEED)
            model.fit(X[mask],Y[mask,j]);regs.append(model);ee.append(export(model))
        models[k]=regs;exports[k]=ee
        print("trained",k,"rows",int(mask.sum()),flush=True)
    clf=HistGradientBoostingClassifier(max_iter=65,max_leaf_nodes=15,learning_rate=.08,min_samples_leaf=35,
            l2_regularization=.2,early_stopping=False,random_state=SEED).fit(X[mask],Y[mask,4])
    return models,clf,{"models":exports,"sold_out":export(clf)}


def evaluate(X,Y,mask,train,models,clf,artifact,naive,kind,leads):
    x=X[mask];actual=Y[mask];base=naive[mask].copy()
    fallback=~np.isfinite(base);base=np.where(fallback,np.median(Y[train],axis=0),base)
    pp={}
    for j,k in enumerate(h2.REG_TARGETS):
        lo,hi=h2.BOUNDS[k]
        pp[k]=np.clip(np.sort(np.column_stack([m.predict(x) for m in models[k]]),axis=1),lo,hi)
    prob=clf.predict_proba(x)[:,1]
    # Portable runtime vs sklearn parity, including classifier probability.
    for i in np.linspace(0,len(x)-1,50,dtype=int):
        p=h2.predict(artifact,x[i])
        for k in h2.REG_TARGETS:
            if not np.allclose(p[k],pp[k][i],atol=2e-5):raise ValueError("Export parity")
        if abs(p["sold_out_probability"]-prob[i])>2e-6:raise ValueError("Classifier parity")
    stats={}
    for j,k in enumerate(h2.REG_TARGETS):
        p=pp[k];y=actual[:,j]
        stats[k]={"p50_mae":round(float(np.mean(abs(y-p[:,1]))),6),
          "rolling_mature_mean_mae":round(float(np.mean(abs(y-base[:,j]))),6),
          "p10_p90_coverage":round(float(np.mean((y>=p[:,0])&(y<=p[:,2]))),6),
          "mean_pinball":round(float(np.mean([mean_pinball_loss(y,p[:,i],alpha=q) for i,q in enumerate(h2.QUANTILES)])),6)}
    y=actual[:,4];probs_base=np.clip(base[:,4],0,1)
    bins=[]
    for lo in np.arange(0,1,.1):
        sel=(prob>=lo)&(prob<(lo+.1) if lo<.9 else prob<=1)
        if sel.any():bins.append({"lo":round(float(lo),2),"n":int(sel.sum()),"mean_pred":round(float(prob[sel].mean()),5),"observed":round(float(y[sel].mean()),5)})
    stats["sold_out"]={"pr_auc_average_precision":round(float(average_precision_score(y,prob)),6),
        "positive_rate":round(float(y.mean()),6),"brier":round(float(brier_score_loss(y,prob)),6),
        "rolling_mature_mean_brier":round(float(brier_score_loss(y,probs_base)),6),"calibration_bins":bins}
    stats["by_type_and_lead"]={}
    for k,label in [(0,"hotel"),(1,"flight")]:
        for lead in h2.LEADS:
            g=(kind[mask]==k)&(leads[mask]==lead)
            if g.any():stats["by_type_and_lead"][f"{label}:{lead}"]={"n":int(g.sum()),"demand_mae":round(float(np.mean(abs(actual[g,0]-pp["remaining_requests"][g,1]))),6),"demand_baseline_mae":round(float(np.mean(abs(actual[g,0]-base[g,0]))),6),"sold_out_brier":round(float(np.mean((actual[g,4]-prob[g])**2)),6)}
    stats["baseline_fallback_count"]=int(fallback[:,0].sum());stats["rows"]=len(x)
    return stats


def run(root,out):
    out.mkdir(parents=True,exist_ok=True)
    m,products,days,A,F,Y=read_history(root)
    X,y,cut,mature,kind,leads,naive,history=prepare(products,days,A,F,Y)
    v0=VAL_FREEZE.toordinal();v1=VAL_END.toordinal();t0=TEST_FREEZE.toordinal()
    train1=(mature<=v0)&(cut<v0)
    val=(cut>=v0)&(cut<v1)&(mature<=t0)
    train2=(mature<=t0)&(cut<t0)
    test=(cut>=t0)
    assert all(a.any() for a in (train1,val,train2,test))
    print("rows",[(k,int(v.sum())) for k,v in (("validation_train",train1),("validation",val),("final_train",train2),("test",test))],flush=True)
    mods,clf,a=fit(X,y,train1);v=evaluate(X,y,val,train1,mods,clf,a,naive,kind,leads)
    mods,clf,a=fit(X,y,train2);t=evaluate(X,y,test,train2,mods,clf,a,naive,kind,leads)
    profiles={}
    for i,p in enumerate(products):
        profiles[p["product_id"]]={str(lead):{"values":[round(float(z),8) for z in history[-1,i,j]],"count":h2.WINDOW,
            "latest_observation":(days[-1]-timedelta(days=lead)).isoformat()} for j,lead in enumerate(LEADS[:-1])}
    # Reference market/hotel link checked against the local verified catalogs.
    market_hash,_,_=load_market(ROOT/"datasets/india_market_calendar/v1",date.max)
    hotel_hash,_=load_hotels(ROOT/"datasets/hotel_catalog/v1")
    if (market_hash,hotel_hash)!=(m["source_market_hash"],m["hotel_catalog_hash"]):raise ValueError("H1 catalog source mismatch")
    a.update(version=h2.VERSION,provenance=h2.PROVENANCE,features=list(h2.FEATURES),quantiles=list(h2.QUANTILES),
        profiles=profiles,market_hash=market_hash,hotel_hash=hotel_hash,training_freeze=TEST_FREEZE.isoformat(),
        history_available_from=(days[-1]+timedelta(days=1)).isoformat(),commercial_forecast_validated=False)
    jwrite(out/"model.json",a)
    metrics={"provenance":h2.PROVENANCE,"commercial_forecast_validated":False,
        "library":sklearn_version,"stride_service_days":3,"validation_train_labels_by":VAL_FREEZE.isoformat(),
        "validation_decision_start":VAL_FREEZE.isoformat(),"validation_decision_end_exclusive":VAL_END.isoformat(),
        "final_train_labels_by":TEST_FREEZE.isoformat(),"test_decision_start":TEST_FREEZE.isoformat(),
        "training_counts":{"validation_fit":int(train1.sum()),"test_fit":int(train2.sum())},
        "validation":v,"test":t,
        "limitations":["Synthetic H1 records only","Prior 28 same-lead snapshots; no target-date snapshot features",
            "Archive passenger index not a historical feature because actual known_at is Dec 2026; seasonality and reconstructed notice flags used",
            "No tuning on test; final model fit freezes prior to test decisions","Stale archive profiles at runtime; no live booking or supplier availability",
            "Simulated full-cycle cancellation share proxy, not future-cohort causal cancellation",
            "Scenario joint dependence assumed, marginal coverage measured not calibrated"]}
    jwrite(out/"metrics.json",metrics)
    jwrite(out/"manifest.json",{"version":h2.VERSION,"market_hash":market_hash,"hotel_hash":hotel_hash,
        "model_sha256":digest(out/"model.json"),"metrics_sha256":digest(out/"metrics.json"),
        "h1_manifest_sha256":digest(root/"manifest.json"),"h1_file_sha256":m["sha256"],"provenance":h2.PROVENANCE})
    print(json.dumps(metrics,indent=2),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--history",type=Path,default=ROOT/"datasets/commercial_history/v1")
    p.add_argument("--out",type=Path,default=ROOT/"datasets/manager_forecast/v2");args=p.parse_args();run(args.history,args.out)
