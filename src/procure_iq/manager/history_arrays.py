"""Verified H1 arrays shared by training and offline historical replay.

The replay-only quote and rejection arrays keep as-of information and future
settlement evidence separate. No sklearn runtime dependency.
"""
import csv
import gzip
import json
from datetime import date, timedelta

import numpy as np

from . import advanced_forecast as h2
from .commercial_history import FIELDS, OUTCOME_FIELDS, VERSION, PROVENANCE, digest, LEADS

def read_history(root, *, replay=False):
    m=json.loads((root/"manifest.json").read_text())
    if m["schema_version"]!=VERSION or m["provenance"]!=PROVENANCE or m["commercial_validated"] is not False or set(m["sha256"])!={"products.csv","checkpoints.csv.gz","outcomes.csv.gz"}:raise ValueError("H1 schema")
    for n,h in m["sha256"].items():
        if digest(root/n)!=h:raise ValueError(f"H1 hash mismatch: {n}")
    with (root/"products.csv").open(newline="",encoding="utf-8") as f:products=list(csv.DictReader(f))
    ids=[r["product_id"] for r in products]
    if len(ids)!=79 or ids!=sorted(set(ids)):raise ValueError("H1 catalog")
    start,end=map(date.fromisoformat,(m["start"],m["end"]))
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    if len(days)<1000:raise ValueError("Use the full H1 archive")
    N,P,L=len(days),len(ids),len(LEADS)
    A=np.empty((N,P,L,len(h2.HISTORY_FIELDS)),np.float32)
    F=np.empty((N,P,L,3),np.float32)
    Y=np.empty((N,P,L,5),np.float32)
    Q=np.empty((N,P,L,4),np.int64) if replay else None
    R=np.empty((N,P,L,2),np.int32) if replay else None
    lookup={v:i for i,v in enumerate(FIELDS)}
    def n(r,k):return int(r[lookup[k]])
    with gzip.open(root/"checkpoints.csv.gz","rt",encoding="utf-8",newline="") as f,gzip.open(root/"outcomes.csv.gz","rt",encoding="utf-8",newline="") as o:
        rr=csv.reader(f);oo=csv.reader(o)
        if tuple(next(rr))!=FIELDS or tuple(next(oo))!=OUTCOME_FIELDS:raise ValueError("H1 columns")
        for d,day in enumerate(days):
            for i,pid in enumerate(ids):
                outcome=next(oo)
                if outcome[:3]!=[pid,day.isoformat(),(day+timedelta(days=1)).isoformat()] or outcome[-1]!=PROVENANCE:raise ValueError("Outcome timestamp/identity")
                requests=int(outcome[6]);bookings=int(outcome[7]);cancel=int(outcome[8]);retail=int(outcome[12])/100
                rows=[]
                for j,lead in enumerate(LEADS):
                    r=next(rr);rows.append(r)
                    if r[:4]!=[pid,day.isoformat(),(day-timedelta(days=lead)).isoformat(),str(lead)] or r[-1]!=PROVENANCE:raise ValueError("Checkpoint timestamp/identity")
                    cs,cb,cc,cr=(n(r,k) for k in ("cumulative_searches","cumulative_booked","cumulative_cancelled","cumulative_rejected"))
                    cap=n(r,"capacity_units");conf=n(r,"confirmed_units");diff=max(1,n(r,"interval_days"))
                    if not 0<=cc<=cb<=cs or not 0<=conf<=cap or requests<cb+cr or conf!=cb-cc:raise ValueError("Checkpoint reconciliation")
                    A[d,i,j]=[cs,cb,cb/max(1,cs),cr,cc/max(1,cb),conf/cap,n(r,"sold_out"),n(r,"searches_interval")/diff,n(r,"booked_interval")/diff,n(r,"retail_price_paise")/100,min(n(r,"quote_a_cost_paise"),n(r,"quote_b_cost_paise"))/100,max(n(r,"quote_a_available_units"),n(r,"quote_b_available_units")),cap]
                    if replay:
                        Q[d,i,j]=[n(r,k) for k in ("quote_a_cost_paise","quote_a_available_units","quote_b_cost_paise","quote_b_available_units")]
                        R[d,i,j]=[int(outcome[10])-cr,(requests-cb-cr)*(max(1,bookings)-cancel)//max(1,bookings)]
                    F[d,i,j]=[n(r,k) for k in ("local_event_known","national_event_known","estimated_window_known")]
                    Y[d,i,j,:4]=[requests-cb-cr,retail,A[d,i,j,10],cancel/max(1,bookings)]
                future=0
                for j in reversed(range(L)):
                    Y[d,i,j,4]=future
                    future=max(future,n(rows[j],"sold_out"),int(n(rows[j],"rejected_interval")>0))
                if int(outcome[7])!=n(rows[-1],"cumulative_booked") or int(outcome[8])!=n(rows[-1],"cumulative_cancelled") or requests!=int(outcome[7])+int(outcome[10]):raise ValueError("Final reconciliation")
        if next(rr,None) is not None or next(oo,None) is not None:raise ValueError("H1 extra rows")
    return (m,products,days,A,F,Y,Q,R) if replay else (m,products,days,A,F,Y)

