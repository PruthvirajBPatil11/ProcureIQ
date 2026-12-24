"""H5: inventory-aware, auditable portfolio limits and explicit stress cases.

All money integer INR paise. Holding scenarios are conservative runoff of the
approved illustrative forecasts, not fresh observations or a calibrated model.
"""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .ledger import Ledger, LedgerError, canonical
from . import opportunities as h3

VERSION="h5-existing-inventory-v1"
SCENARIOS=20
TAIL=2
STRESS_DEMAND_PCT=80
STRESS_PRICE_PCT=85
STRESS_LIMIT_MULTIPLIER=2
CAPS=(("city_cap_pct","city"),("supplier_cap_pct","supplier"),("type_cap_pct","product_type"))


def _hash(value):
    return sha256(canonical(value).encode()).hexdigest()


def group_keys(row):
    # Normalize whitespace and case only. No claim to resolve supplier aliases.
    return [(k," ".join(row[field].casefold().split())) for k,field in CAPS]


def tail_loss(vals):
    return (sum(sorted((max(0,-v) for v in vals),reverse=True)[:TAIL])+TAIL-1)//TAIL


def risk(vals):
    return {"expected_contribution_paise":sum(vals)//SCENARIOS,
            "cvar_paise":tail_loss(vals),"worst_loss_paise":max(0,-min(vals)),
            "scenario_profits_paise":vals}


def vectors(demand,prices,units,cost):
    if (len(demand)!=SCENARIOS or len(prices)!=SCENARIOS or
        any(type(x) is not int or x<0 for x in [*demand,*prices])):
        raise ValueError("Invalid scenario vector")
    base=[min(units,d)*v-cost for d,v in zip(demand,prices,strict=True)]
    stress=[min(units,d*STRESS_DEMAND_PCT//100)*(v*STRESS_PRICE_PCT//100)-cost
            for d,v in zip(demand,prices,strict=True)]
    return base,stress


def holding_scenarios(row,position,decision,today,fees,duplicate=False):
    """Remaining units only. Never credit realized proceeds or speculative uplift."""
    units=row["units"]-row["sold"]-row["expired"]
    cost=units*row["unit_cost"]
    service=date.fromisoformat(row["service_date"])
    reason="approved_forecast_runoff"
    if service<=today:reason="service_due_or_past"
    elif duplicate:reason="shared_demand_overlap"
    elif position is None:reason="no_verified_forecast"
    elif decision>today:raise ValueError("Future approved plan")
    if reason!="approved_forecast_runoff":
        return reason,[-cost]*SCENARIOS,[-cost]*SCENARIOS
    demand=position.get("event_sensitivity",{}).get("no_event_demand",position["demand"])
    prices=position["net_prices"]
    # Validate original arrays before transformation. Time decay represents a
    # conservative remaining sales window, not an estimated booking curve.
    vectors(demand,prices,units,cost)
    age_num=min((service-today).days,max(1,(service-decision).days))
    age_den=max(1,(service-decision).days)
    original_ask=position["ask_paise"];ask=row["ask"]
    # No upside from price changes: mark down net receipts and haircut demand
    # if the manager raised the ask. Cap net receipts at the current ask after fees.
    remaining_demand=[max(0,d-row["sold"])*age_num//age_den*min(ask,original_ask)//ask for d in demand]
    remaining_prices=[min(v*min(ask,original_ask)//original_ask,ask*(100-fees)//100) for v in prices]
    normal,stress=vectors(remaining_demand,remaining_prices,units,cost)
    return reason,normal,stress


def capture(ledger,db,today,p):
    """Capture all open holdings, using the same verified ledger transaction."""
    ledger.verify_journal(db)
    cash,outstanding=Ledger._reconcile(db)
    rows=[r for r in Ledger._lots(db) if r["units"]>r["sold"]+r["expired"]]
    open_ids={r["id"] for r in rows}
    groups=Counter((r["product_type"],r["origin"],r["city"],r["service_date"]) for r in rows)
    approved={}
    for rec in db.execute("SELECT p.payload,a.receipt FROM buying_plans p JOIN buying_approvals a ON p.id=a.plan_id"):
        plan=json.loads(rec["payload"]); receipt=json.loads(rec["receipt"])
        for lot_id,pos in zip(receipt["lot_ids"],plan["positions"],strict=True):
            if lot_id in open_ids:approved[lot_id]=(pos,date.fromisoformat(plan["as_of_ist"]),plan["plan_hash"])
    base=[0]*SCENARIOS; stress=[0]*SCENARIOS; exposure=defaultdict(int); evidence=[]; reasons=Counter()
    try:
        for r in rows:
            pos,decision,source=approved.get(r["id"],(None,None,None))
            dup=groups[r["product_type"],r["origin"],r["city"],r["service_date"]]>1
            kind,normal,adverse=holding_scenarios(r,pos,decision,today,p["fees_pct"],dup)
            units=r["units"]-r["sold"]-r["expired"];cost=units*r["unit_cost"]
            for key in group_keys(r):exposure[key]+=cost
            base=[a+b for a,b in zip(base,normal,strict=True)]
            stress=[a+b for a,b in zip(stress,adverse,strict=True)]
            reasons[kind]+=1
            evidence.append({"lot_id":r["id"],"version":r["version"],"remaining_units":units,
                 "capital_paise":cost,"source_plan_hash":source,"reason":kind,
                 "service_date":r["service_date"],"product":r["product"],
                 "groups":group_keys(r),"current_ask_paise":r["ask"],
                 "scenario_profits_paise":normal,"stress_profits_paise":adverse,
                 "worst_loss_paise":max(0,-min(adverse))})
        if sum(r["capital_paise"] for r in evidence)!=outstanding:raise ValueError("Outstanding mismatch")
    except (KeyError,ValueError,TypeError,ZeroDivisionError,OverflowError):
        raise LedgerError(409,"Existing inventory evidence could not be reconciled.") from None
    # Full evidence enters digest; only bounded rows enter each plan.
    evidence.sort(key=lambda r:r["lot_id"])
    largest=sorted(evidence,key=lambda r:(-r["worst_loss_paise"],r["lot_id"]))[:12]
    return {"snapshot_hash":_hash(evidence),"as_of_ist":today.isoformat(),"cash_paise":cash["cash"],
        "outstanding_paise":outstanding,"open_lot_count":len(rows),"valuation_counts":dict(sorted(reasons.items())),
        "base":base,"stress":stress,
        "exposure":[{"group":g,"name":n,"capital_paise":v} for (g,n),v in sorted(exposure.items())],
        "largest_stressed_holdings":[{k:r[k] for k in ("lot_id","product","service_date","remaining_units","capital_paise","reason","worst_loss_paise")} for r in largest]}


def limits(snapshot,budget,profile,p):
    envelope=snapshot["outstanding_paise"]+budget
    pct=p["risk_profiles"][profile]["limit_pct"]
    return envelope,envelope*pct//100,STRESS_LIMIT_MULTIPLIER*(envelope*pct//100)


def _exp(snapshot):
    return {(r["group"],r["name"]):r["capital_paise"] for r in snapshot["exposure"]}


def breach(snapshot,budget,profile,p):
    envelope,limit,stress_limit=limits(snapshot,budget,profile,p)
    reasons=[]
    if tail_loss(snapshot["base"])>limit:reasons.append("existing_cvar_limit")
    if max(0,-min(snapshot["stress"]))>stress_limit:reasons.append("existing_stress_limit")
    for (g,n),v in sorted(_exp(snapshot).items()):
        if v>envelope*p[g]//100:reasons.append("existing_concentration:"+g+":"+n)
    return reasons


def option_vectors(o):
    base=h3.no_event_position(o)
    normal,stress=vectors(base["demand"],base["net_prices"],o["units"],o["capital_paise"])
    if normal!=base["scenario_profits_paise"] or any(a<b for a,b in zip(o["scenario_profits_paise"],normal,strict=True)):
        raise ValueError("No-event scenario mismatch")
    return normal,stress


def report(snapshot,positions,budget,profile,p,*,strict=True):
    """Exact independent integer post-solve/reapproval audit."""
    envelope,limit,stress_limit=limits(snapshot,budget,profile,p)
    pre_breaches=breach(snapshot,budget,profile,p)
    current=snapshot["outstanding_paise"];cost=0
    before=snapshot["base"]; old_stress=snapshot["stress"]
    new=[0]*SCENARIOS;new_no_event=[0]*SCENARIOS;new_stress=[0]*SCENARIOS
    exp=_exp(snapshot); old_exp=exp.copy(); new_exp=defaultdict(int)
    for o in positions:
        cost+=o["capital_paise"]
        base,stress=option_vectors(o)
        new=[a+b for a,b in zip(new,o["scenario_profits_paise"],strict=True)]
        new_no_event=[a+b for a,b in zip(new_no_event,base,strict=True)]
        new_stress=[a+b for a,b in zip(new_stress,stress,strict=True)]
        for key in group_keys(o):
            exp[key]=exp.get(key,0)+o["capital_paise"];new_exp[key]+=o["capital_paise"]
    combined=[a+b for a,b in zip(before,new,strict=True)]
    baseline=[a+b for a,b in zip(before,new_no_event,strict=True)]
    adverse=[a+b for a,b in zip(old_stress,new_stress,strict=True)]
    cvar=tail_loss(baseline);prior_cvar=tail_loss(before);new_cvar=tail_loss(new_no_event)
    pct=p["risk_profiles"][profile]["limit_pct"];penalty=p["risk_profiles"][profile]["penalty"]
    new_limit=budget*pct//100
    incremental=sum(new_no_event)//SCENARIOS-penalty*(cvar-prior_cvar)
    violations=[]
    if cost>budget or cost>snapshot["cash_paise"]:violations.append("new_cash_limit")
    if cvar>limit or tail_loss(combined)>limit:violations.append("combined_cvar_limit")
    if max(0,-min(adverse))>stress_limit:violations.append("combined_stress_limit")
    if new_cvar>new_limit or max(0,-min(new_stress))>STRESS_LIMIT_MULTIPLIER*new_limit:violations.append("new_risk_limit")
    for (g,n),v in sorted(exp.items()):
        if v>envelope*p[g]//100:violations.append("combined_concentration:"+g+":"+n)
    for (g,n),v in sorted(new_exp.items()):
        if v>budget*p[g]//100:violations.append("new_concentration:"+g+":"+n)
    if positions and (incremental<=0 or sum(new_no_event)//SCENARIOS-penalty*new_cvar<=0):violations.append("nonpositive_incremental_objective")
    if strict and positions and (pre_breaches or violations):raise ValueError("Portfolio risk audit")
    return {"version":VERSION,"snapshot_hash":snapshot["snapshot_hash"],"as_of_ist":snapshot["as_of_ist"],
        "open_lot_count":snapshot["open_lot_count"],"valuation_counts":snapshot["valuation_counts"],
        "largest_stressed_holdings":snapshot["largest_stressed_holdings"],
        "envelope_paise":envelope,"existing_capital_paise":current,"new_budget_paise":budget,
        "new_capital_paise":cost,"combined_capital_paise":current+cost,
        "cash_before_paise":snapshot["cash_paise"],"cash_after_paise":snapshot["cash_paise"]-cost,
        "combined_cvar_limit_paise":limit,"combined_stress_limit_paise":stress_limit,
        "new_stress_limit_paise":STRESS_LIMIT_MULTIPLIER*new_limit,
        "before":risk(before),"after":risk(combined),"after_no_event":risk(baseline),
        "before_stress_worst_loss_paise":max(0,-min(old_stress)),
        "after_stress_worst_loss_paise":max(0,-min(adverse)),
        "stress_scenario_profits_paise":adverse,
        "new_stress_worst_loss_paise":max(0,-min(new_stress)),
        "incremental_no_event_objective_paise":incremental,
        "incremental_cvar_paise":cvar-prior_cvar,"preexisting_breaches":pre_breaches,
        "violations":violations,"eligible":not pre_breaches and not violations,
        "exposure":[{"group":g,"name":n,"existing_paise":old_exp.get((g,n),0),"new_paise":new_exp.get((g,n),0),
                    "combined_paise":v,"limit_paise":envelope*p[g]//100} for (g,n),v in sorted(exp.items())]}


def solve(options,snapshot,budget,profile,p,audit):
    """MILP with fixed holding vectors, no-event CVaR and stressed worst loss.

    Retain original new-plan limits as additional constraints; never allow
    speculative holding profit to waive the incremental risk controls.
    """
    empty=audit([],budget,profile,p)
    if breach(snapshot,budget,profile,p):return [],empty,"existing_portfolio_limit_breach"
    if not options:return [],empty,"no_eligible_options"
    envelope,limit,stress_limit=limits(snapshot,budget,profile,p)
    n=len(options);eta_new=n;z_new=n+1;eta_all=n+1+SCENARIOS;z_all=eta_all+1
    dim=n+2*(1+SCENARIOS)
    vals=[];rows=[];cols=[];upper=[]
    def constraint(items,cap):
        r=len(upper);upper.append(cap)
        for i,v in items:
            if v:rows.append(r);cols.append(i);vals.append(v)
    scale=max(budget,envelope)
    capital=[o["capital_paise"]/scale for o in options]
    constraint(enumerate(capital),budget/scale)
    constraint(((i,1) for i in range(n)),p["max_positions"])
    bykey=defaultdict(list); bygroup=defaultdict(list); existing=_exp(snapshot)
    for i,o in enumerate(options):
        bykey[o.get("choice_group",o["key"])].append(i)
        for key in group_keys(o):bygroup[key].append(i)
    for indexes in bykey.values():constraint(((i,1) for i in indexes),1)
    for key,indexes in bygroup.items():
        g,_=key;cap=min(budget*p[g]//100,envelope*p[g]//100-existing.get(key,0))
        constraint(((i,capital[i]) for i in indexes),cap/scale)
    forecasts=[option_vectors(o) for o in options]
    new_limit=budget*p["risk_profiles"][profile]["limit_pct"]//100
    for s in range(SCENARIOS):
        base=[(i,-v[0][s]/scale) for i,v in enumerate(forecasts)]
        stress=[(i,-v[1][s]/scale) for i,v in enumerate(forecasts)]
        constraint(base+[(eta_new,-1),(z_new+s,-1)],0)
        constraint(base+[(eta_all,-1),(z_all+s,-1)],snapshot["base"][s]/scale)
        constraint(stress,STRESS_LIMIT_MULTIPLIER*new_limit/scale)
        constraint(stress,(stress_limit+snapshot["stress"][s])/scale)
    constraint([(eta_new,1)]+[(z_new+s,1/TAIL) for s in range(SCENARIOS)],new_limit/scale)
    constraint([(eta_all,1)]+[(z_all+s,1/TAIL) for s in range(SCENARIOS)],limit/scale)
    penalty=p["risk_profiles"][profile]["penalty"]
    returns=[sum(v[0])/SCENARIOS/scale for v in forecasts]
    # New stand-alone objective cannot be negative even if combined CVaR
    # decreases. Exact strict-positive gate follows the approximate solver.
    constraint([(i,-r) for i,r in enumerate(returns)]+[(eta_new,penalty)]+
               [(z_new+s,penalty/TAIL) for s in range(SCENARIOS)],0)
    objective=np.array([-r for r in returns]+[0]*(1+SCENARIOS)+[penalty]+[penalty/TAIL]*SCENARIOS)
    matrix=coo_matrix((vals,(rows,cols)),shape=(len(upper),dim)).tocsc()
    result=milp(objective,integrality=np.r_[np.ones(n),np.zeros(dim-n)],
          bounds=Bounds(np.zeros(dim),np.r_[np.ones(n),np.full(dim-n,np.inf)]),
          constraints=LinearConstraint(matrix,-np.inf,upper),
          options={"time_limit":p["solver_time_seconds"],"mip_rel_gap":0.005})
    if result.status not in (0,1) or result.x is None or not np.all(np.isfinite(result.x[:n])) or np.max(np.abs(result.x[:n]-np.rint(result.x[:n])))>1e-5:
        return [],empty,"no_verified_solver_solution"
    chosen=[o for o,x in zip(options,result.x[:n],strict=True) if x>.5]
    if not chosen:return [],empty,"no_positive_risk_adjusted_plan"
    try:
        metrics=audit(chosen,budget,profile,p)
        audit([h3.no_event_position(o) for o in chosen],budget,profile,p)
        report(snapshot,chosen,budget,profile,p)
        if metrics["objective_paise"]<=0:raise ValueError("No positive plan")
    except ValueError:return [],empty,"exact_portfolio_audit_rejected"
    chosen.sort(key=lambda c:(c["service_date"],c["city"],c["key"]))
    return chosen,metrics,"optimal_within_gap" if result.status==0 else "time_limit_verified_feasible"
