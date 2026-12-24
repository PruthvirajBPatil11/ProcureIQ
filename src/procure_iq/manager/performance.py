"""Point-in-time, settlement-derived feedback for simulated INR procurement.

Only verified optimized lots that are closed AND past their service date train
the conservative correction. Manual simulation outcomes are accounting facts,
but never forecast labels. Sold units are censored by inventory quantity.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta
from fractions import Fraction
from hashlib import sha256
import json

from .ledger import IST, LedgerError, canonical, stamp

LEARNING_VERSION = "settled-cohort-shrinkage-v1"
LOOKBACK_DAYS = 365
MIN_LOTS = 5
MIN_SERVICE_DATES = 3
PRIOR_LOTS = 10
MIN_DEMAND_PCT = 60
MIN_PRICE_PCT = 70
MATERIAL_PCT = 5
SCENARIOS = 20
MAX_SHADOW_TARGETS = 500


def cohort_key(row):
    # Hotels pool within a city; flights preserve the directed route.
    return "|".join((row["product_type"],row["origin"] or "",row["city"]))


def cohort_label(key):
    kind,origin,city=key.split("|")
    return f"{origin} → {city}" if kind=="flight" else f"{city} hotels"


def _scenario(demand, prices, units, cost):
    if (len(demand)!=SCENARIOS or len(prices)!=SCENARIOS or
        any(type(v) is not int or v<0 for v in [*demand,*prices])):
        raise ValueError("Invalid scenario")
    sold=sum(min(units,d) for d in demand)
    receipts=sum(min(units,d)*p for d,p in zip(demand,prices,strict=True))
    return sold,receipts,receipts-units*cost*SCENARIOS


def read_outcomes(ledger, db):
    """Verify all immutable plan links and the journal in the SAME read snapshot."""
    try:
        ledger.verify_journal(db)
        lots={r["id"]:dict(r) for r in db.execute("SELECT * FROM lots")}
        for row in lots.values():
            row.update(net_receipts_paise=0,fees_paise=0,realized_paise=0,
                       last_outcome_seq=0,last_outcome_at=None,purchase_seq=None,
                       plan_id=None,forecast=None)
        trend=defaultdict(int)
        for entry in db.execute("SELECT * FROM journal ORDER BY seq"):
            if entry["action"]=="initialize":continue
            row=lots[entry["lot_id"]]
            if entry["action"]=="purchase":row["purchase_seq"]=entry["seq"]
            elif entry["action"] in ("settle_sale","expire"):
                detail=json.loads(entry["detail"])
                row["net_receipts_paise"]+=entry["cash_delta"]
                row["fees_paise"]+=detail.get("fees_paise",0)
                row["realized_paise"]+=entry["realized_delta"]
                row["last_outcome_seq"]=entry["seq"]
                row["last_outcome_at"]=entry["at"]
                day=datetime.fromisoformat(entry["at"]).astimezone(IST).date().isoformat()
                trend[day]+=entry["realized_delta"]
        for record in db.execute("""SELECT p.payload,a.receipt FROM buying_plans p
                  JOIN buying_approvals a ON p.id=a.plan_id ORDER BY p.id"""):
            plan=json.loads(record["payload"]); receipt=json.loads(record["receipt"])
            for lot_id,pos in zip(receipt["lot_ids"],plan["positions"],strict=True):
                row=lots[lot_id]
                deployed=_scenario(pos["demand"],pos["net_prices"],row["units"],row["unit_cost"])
                baseline_demand=pos.get("baseline_demand",pos["demand"])
                baseline_prices=pos.get("baseline_net_prices",pos["net_prices"])
                baseline=_scenario(baseline_demand,baseline_prices,row["units"],row["unit_cost"])
                if deployed[2]//SCENARIOS!=pos["expected_contribution_paise"]:
                    raise ValueError("Forecast expectation mismatch")
                row["plan_id"]=plan["plan_id"]
                row["forecast"]={"generated_at":plan["generated_at"],"as_of":plan["as_of_ist"],
                    "ledger_revision":plan["ledger_revision"],"model_version":plan["model_version"],
                    "expected_sold_numerator":deployed[0],"expected_receipts_numerator":deployed[1],
                    "expected_contribution_paise":deployed[2]//SCENARIOS,
                    "baseline_sold_numerator":baseline[0],"baseline_receipts_numerator":baseline[1],
                    "baseline_demand":baseline_demand,"baseline_prices":baseline_prices,
                    "learning":pos.get("learning"),"event_adjusted":bool(pos.get("event_sensitivity",{}).get("uplift_pct")),
                    "strategy_adjusted":bool(pos.get("purchase_strategy"))}
        return list(lots.values()),dict(sorted(trend.items()))
    except (KeyError,TypeError,ValueError,IndexError,AttributeError,OverflowError):
        raise LedgerError(409,"Performance evidence did not pass journal/forecast verification.") from None


def _eligible(row,today,revision,now):
    service=date.fromisoformat(row["service_date"])
    return (row["forecast"] is not None and not row["forecast"].get("event_adjusted",False) and not row["forecast"].get("strategy_adjusted",False) and row["sold"]+row["expired"]==row["units"]
            and today-timedelta(days=LOOKBACK_DAYS)<=service<today
            and 0<row["last_outcome_seq"]<=revision and row["last_outcome_at"] is not None
            and row["last_outcome_at"]<=now and row["forecast"]["generated_at"]<=now)


def training_rows(rows,today,revision,now):
    return [r for r in rows if _eligible(r,today,revision,now)]


def snapshot_hash(training):
    evidence=[{"id":r["id"],"service_date":r["service_date"],"closure_seq":r["last_outcome_seq"],
        "sold":r["sold"],"receipts":r["net_receipts_paise"],"baseline_sold":r["forecast"]["baseline_sold_numerator"],
        "baseline_receipts":r["forecast"]["baseline_receipts_numerator"]} for r in sorted(training,key=lambda r:r["id"])]
    return sha256(canonical(evidence).encode()).hexdigest()


def _factor(observations,floor):
    # Each lot contributes at most one ratio. Clip to [0,1]: no upward learning
    # from censored capacity. Ten prior lots at 100% shrink noisy estimates.
    dates=len({d for _,d in observations}); n=len(observations)
    if n<MIN_LOTS or dates<MIN_SERVICE_DATES:
        return 100,n,dates,"insufficient_evidence"
    # Quantize each ratio to integer basis points before aggregation; avoids
    # unbounded common-denominator growth across heterogeneous sale prices.
    observed_bp=sum(max(0,min(10000,r.numerator*10000//r.denominator)) for r,_ in observations)
    pct=max(floor,min(100,round(Fraction(observed_bp+PRIOR_LOTS*10000,100*(n+PRIOR_LOTS)))))
    if pct>100-MATERIAL_PCT:return 100,n,dates,"no_material_downside"
    return pct,n,dates,"downside_adjustment"


def cohort_learning(training):
    groups=defaultdict(list)
    for r in training:groups[cohort_key(r)].append(r)
    result={}
    for key,rows in sorted(groups.items()):
        demand=[];prices=[]
        for r in rows:
            f=r["forecast"]; service=r["service_date"]
            bs,br=f["baseline_sold_numerator"],f["baseline_receipts_numerator"]
            if bs>0:
                demand.append((Fraction(r["sold"]*SCENARIOS,bs),service))
            # Actual net receipt per settled unit vs modeled revenue per
            # predicted sold unit. Zero sold is NOT a zero observed sale price.
            if r["sold"]>0 and br>0 and bs>0:
                prices.append((Fraction(r["net_receipts_paise"]*bs,r["sold"]*br),service))
        dp,dn,dd,ds=_factor(demand,MIN_DEMAND_PCT)
        pp,pn,pd,ps=_factor(prices,MIN_PRICE_PCT)
        result[key]={"cohort":key,"label":cohort_label(key),"closed_lots":len(rows),
            "distinct_service_dates":len({r["service_date"] for r in rows}),
            "latest_service_date":max(r["service_date"] for r in rows),
            "demand_pct":dp,"demand_samples":dn,"demand_dates":dd,"demand_status":ds,
            "net_price_pct":pp,"price_samples":pn,"price_dates":pd,"price_status":ps}
    return result


def feedback_for(row,cohorts):
    key=cohort_key(row)
    return cohorts.get(key,{"cohort":key,"label":cohort_label(key),"closed_lots":0,
        "distinct_service_dates":0,"latest_service_date":None,"demand_pct":100,
        "demand_samples":0,"demand_dates":0,"demand_status":"insufficient_evidence",
        "net_price_pct":100,"price_samples":0,"price_dates":0,"price_status":"insufficient_evidence"})


def adjust_offer(offer,cohorts):
    feedback=feedback_for(offer,cohorts)
    return offer|{"baseline_demand":offer["demand"][:],"baseline_net_prices":offer["net_prices"][:],
        "demand":[d*feedback["demand_pct"]//100 for d in offer["demand"]],
        "net_prices":[p*feedback["net_price_pct"]//100 for p in offer["net_prices"]],
        "learning":feedback}


def learning_snapshot(ledger,db,today,revision,now,forecast_mode=None):
    rows,_=read_outcomes(ledger,db)
    history=training_rows(rows,today,revision,now)
    # Mode-specific correction keeps the two engines comparable and prevents
    # synthetic simulation misses from being treated as ML residuals.
    if forecast_mode is not None:
        from .forecast import VERSION
        from .advanced_forecast import VERSION as ADVANCED_VERSION
        versions={"ml":VERSION,"advanced":ADVANCED_VERSION}
        history=[r for r in history if (r["forecast"]["model_version"]==versions[forecast_mode] if forecast_mode in versions else r["forecast"]["model_version"] not in versions.values())]
    return {"version":LEARNING_VERSION,"evidence_hash":snapshot_hash(history),
            "eligible_closed_lots":len(history),"cohorts":cohort_learning(history)}


def _mature(row,today,now):
    return (row["sold"]+row["expired"]==row["units"] and
            date.fromisoformat(row["service_date"])<today and
            row["last_outcome_at"] is not None and row["last_outcome_at"]<=now)


def _mean_absolute(total,n,denominator=1):
    return round(total/(n*denominator),2) if n else None


def shadow_evaluation(rows,mature):
    """Fixed-lot retrospective comparison, not alternative allocation or P&L."""
    groups=defaultdict(list)
    for row in rows:
        if row["forecast"]:groups[cohort_key(row)].append(row)
    eligible=sorted((r for r in mature if r["forecast"] and not r["forecast"].get("event_adjusted",False) and not r["forecast"].get("strategy_adjusted",False)),key=lambda r:(r["purchase_seq"],r["id"]))
    targets=eligible[-MAX_SHADOW_TARGETS:]
    n=0; base_sold=adjust_sold=base_profit=adjust_profit=0
    for r in targets:
        f=r["forecast"]
        # Refit only with evidence that was closed, past service and observed
        # before the original decision (revision AND timestamp, not target labels).
        training=training_rows([x for x in groups[cohort_key(r)] if x["forecast"]["model_version"]==f["model_version"]],date.fromisoformat(f["as_of"]),
                               f["ledger_revision"],f["generated_at"])
        fb=feedback_for(r,cohort_learning(training))
        if fb["demand_pct"]==100 and fb["net_price_pct"]==100:continue
        bs,_,bp=_scenario(f["baseline_demand"],f["baseline_prices"],r["units"],r["unit_cost"])
        ss,_,sp=_scenario([d*fb["demand_pct"]//100 for d in f["baseline_demand"]],
                          [p*fb["net_price_pct"]//100 for p in f["baseline_prices"]],r["units"],r["unit_cost"])
        base_sold+=abs(bs-r["sold"]*SCENARIOS);adjust_sold+=abs(ss-r["sold"]*SCENARIOS)
        base_profit+=abs(bp-r["realized_paise"]*SCENARIOS)
        adjust_profit+=abs(sp-r["realized_paise"]*SCENARIOS);n+=1
    return {"evaluated_lots":n,"candidate_lots":len(eligible),"checked_lots":len(targets),
        "cap":MAX_SHADOW_TARGETS,"baseline_sold_mae_units":_mean_absolute(base_sold,n,SCENARIOS),
        "adjusted_sold_mae_units":_mean_absolute(adjust_sold,n,SCENARIOS),
        "baseline_contribution_mae_paise":_mean_absolute(base_profit,n,SCENARIOS),
        "adjusted_contribution_mae_paise":_mean_absolute(adjust_profit,n,SCENARIOS),
        "scope":"Retrospective fixed-purchased-lot shadow comparison; not counterfactual profit or commercial validation."}


def _report_row(row,today,now):
    f=row["forecast"]; mature=_mature(row,today,now)
    return {"lot_id":row["id"],"reference":row["reference"],"product_type":row["product_type"],
        "city":row["city"],"origin":row["origin"],"service_date":row["service_date"],
        "units":row["units"],"sold":row["sold"],"expired":row["expired"],
        "remaining":row["units"]-row["sold"]-row["expired"],"capital_paise":row["units"]*row["unit_cost"],
        "net_receipts_paise":row["net_receipts_paise"],"fees_paise":row["fees_paise"],
        "realized_paise":row["realized_paise"],"mature":mature,"plan_id":row["plan_id"],
        "expected_contribution_paise":f["expected_contribution_paise"] if f else None,
        "expected_sold_units":round(f["expected_sold_numerator"]/SCENARIOS,2) if f else None,
        "contribution_error_paise":row["realized_paise"]-f["expected_contribution_paise"] if f and mature else None,
        "cohort":cohort_key(row)}


def performance_report(ledger, city="all", product_type="all", offset=0, limit=20):
    today=ledger._today();now=stamp(ledger.clock())
    with ledger.transaction() as db:
        rows,trend=read_outcomes(ledger,db)
        cash,outstanding=ledger._reconcile(db)
        revision=db.execute("SELECT COALESCE(MAX(seq),0) FROM journal").fetchone()[0]
    mature=[r for r in rows if _mature(r,today,now)]
    modeled=[r for r in mature if r["forecast"]]
    num=len(modeled)
    sold_abs=sum(abs(r["forecast"]["expected_sold_numerator"]-r["sold"]*SCENARIOS) for r in modeled)
    profit_abs=sum(abs(r["forecast"]["expected_contribution_paise"]-r["realized_paise"]) for r in modeled)
    history=training_rows(rows,today,revision,now)
    cohorts=cohort_learning(history)
    selected=[r for r in rows if (city=="all" or r["city"]==city) and
               (product_type=="all" or r["product_type"]==product_type)]
    selected.sort(key=lambda r:(r["service_date"],r["purchase_seq"]),reverse=True)
    mature_groups=defaultdict(list)
    for r in mature:mature_groups[cohort_key(r)].append(r)
    attribution=[]
    for key,records in sorted(mature_groups.items()):
        attribution.append({"cohort":key,"label":cohort_label(key),"lots":len(records),
            "modeled_lots":sum(r["forecast"] is not None for r in records),
            "units":sum(r["units"] for r in records),"sold":sum(r["sold"] for r in records),
            "expired":sum(r["expired"] for r in records),
            "settled_contribution_paise":sum(r["net_receipts_paise"]-r["sold"]*r["unit_cost"] for r in records),
            "expired_cost_paise":sum(r["expired"]*r["unit_cost"] for r in records),
            "realized_paise":sum(r["realized_paise"] for r in records)})
    attribution.sort(key=lambda x:(x["realized_paise"],x["cohort"]))
    by_type={}
    for kind in ("hotel","flight"):
        records=[r for r in rows if r["product_type"]==kind]
        by_type[kind]={"purchased_units":sum(r["units"] for r in records),
                       "settled_units":sum(r["sold"] for r in records),
                       "expired_units":sum(r["expired"] for r in records),
                       "unsold_units":sum(r["units"]-r["sold"]-r["expired"] for r in records)}
    # Aggregate all-journal cumulative contribution into at most 365 recent
    # active dates, preserving the earlier balance as the chart's initial base.
    cumulative=0; points=[]
    for day,value in trend.items():
        cumulative+=value
        points.append({"date":day,"realized_delta_paise":value,"cumulative_realized_paise":cumulative})
    return {"currency":"INR","as_of_ist":today.isoformat(),"ledger_revision":revision,
        "mode":"simulation","execution_authorized":False,"commercial_forecast_validated":False,
        "metrics":{"opening_budget_paise":cash["opening"],"available_cash_paise":cash["cash"],
            "realized_net_paise":cash["realized"],"outstanding_cost_paise":outstanding,
            "settled_contribution_paise":sum(r["net_receipts_paise"]-r["sold"]*r["unit_cost"] for r in rows),
            "expired_cost_paise":sum(r["expired"]*r["unit_cost"] for r in rows),
            "settled_receipts_paise":cash["receipts"],"fees_paise":sum(r["fees_paise"] for r in rows),
            "purchased_units":sum(r["units"] for r in rows),"settled_units":sum(r["sold"] for r in rows),
            "expired_units":sum(r["expired"] for r in rows),"mature_lots":len(mature),
            "profitable_mature_lots":sum(r["realized_paise"]>0 for r in mature),
            "loss_mature_lots":sum(r["realized_paise"]<0 for r in mature),
            "breakeven_mature_lots":sum(r["realized_paise"]==0 for r in mature),
            "mature_modeled_lots":num,"expected_contribution_paise":sum(r["forecast"]["expected_contribution_paise"] for r in modeled) if num else None,
            "actual_contribution_paise":sum(r["realized_paise"] for r in modeled) if num else None,
            "sold_mae_units":_mean_absolute(sold_abs,num,SCENARIOS),
            "contribution_mae_paise":_mean_absolute(profit_abs,num)},
        "learning":{"version":LEARNING_VERSION,"lookback_days":LOOKBACK_DAYS,"minimum_lots":MIN_LOTS,
            "minimum_distinct_service_dates":MIN_SERVICE_DATES,"prior_lots":PRIOR_LOTS,
            "eligible_closed_lots":len(history),"cohorts":list(cohorts.values()),
            "adjusted_cohorts":sum(c["demand_pct"]<100 or c["net_price_pct"]<100 for c in cohorts.values())},
        "shadow":shadow_evaluation(rows,mature),"trend":points[-365:],"trend_total_dates":len(points),
        "mature_cohorts":attribution,"by_type":by_type,
        "lot_history":{"total":len(selected),"offset":offset,"limit":limit,
            "records":[_report_row(r,today,now) for r in selected[offset:offset+limit]]},
        "notes":["Only finished lots with service dates in the past enter forecast comparisons.",
            "Manual purchases and event-uplift-adjusted lots affect accounting but never train the forecast correction.",
            "Learned factors can reduce assumed demand or net price only; no causal uplift, automated pricing or real transaction.",
            "Actual sold units are inventory-censored. All outcomes are manager-recorded simulations."]}
