"""Independently reconcile H6 report trade cash flows, pairs and common coverage.

This verifies evidence consistency, not authenticity or modeled forecast quality.
Regenerate the report from verified local archives to reproduce decisions.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path

from procure_iq.manager.replay import HORIZONS, POLICIES, VERSION


def require(condition,message):
    if not condition:raise ValueError(message)


def verify(report):
    require(report["version"]==VERSION and report["commercial_validated"] is False and
            report["execution_authorized"] is False,"Report version/provenance")
    require(set(report["horizons"])==set(HORIZONS),"Missing horizon")
    initial=report["initial_budget_paise_per_strategy_horizon"]
    count=report["cohorts_per_horizon"]; trade_count=0
    for h,lead in HORIZONS.items():
        horizon=report["horizons"][h]
        require(horizon["lead_days"]==lead and set(horizon["strategies"])==set(POLICIES),"Horizon mismatch")
        reference=horizon["strategies"]["buy_none"]["cohort_results"]
        require(len(reference)==count and len({r["service_date"] for r in reference})==count,"Cohorts")
        for mode in POLICIES:
            r=horizon["strategies"][mode]; trades=r["trades"]; rows=r["cohort_results"]
            require(len(rows)==count and len(trades)==r["purchases"],"Trade or cohort counts")
            require(mode!="buy_none" or not trades,"Buy-none purchased units")
            events=defaultdict(lambda:[0,0]); sums=Counter(); byday=defaultdict(Counter); seen=set()
            trade_count+=len(trades)
            for t in trades:
                d=date.fromisoformat(t["decision"]);s=date.fromisoformat(t["service_date"]);m=date.fromisoformat(t["settled_at"])
                key=(t["product_id"],s)
                require(key not in seen and s-d==timedelta(days=lead) and m==s+timedelta(days=1),"Duplicate/time")
                seen.add(key)
                require(t["units"] in (5,10,20) and t["capital"]==t["units"]*t["unit_cost_paise"] and
                        t["units"]==t["bought"]==t["sold"]+t["expired"] and min(t["sold"],t["expired"],t["proceeds"])>=0 and
                        t["contribution"]==t["proceeds"]-t["capital"] and t["blocked_coverage_upper_bound"]<=t["sold"],
                        "Trade accounting")
                require(t["stress_contribution"]<=t["contribution"],"Stress improved realized return")
                events[d][1]+=t["capital"];events[m][0]+=t["proceeds"]
                for k in ("bought","sold","expired","capital","proceeds","contribution","stress_contribution","blocked_coverage_upper_bound"):
                    sums[k]+=t[k];byday[t["service_date"]][k]+=t[k]
            # Settlement happens before purchases on matching days.
            cash=initial; min_cash=cash; peak=0; outstanding=0
            matured=Counter()
            for t in trades:matured[date.fromisoformat(t["settled_at"])]+=t["capital"]
            for day,(receipts,debits) in sorted(events.items()):
                outstanding-=matured[day];cash+=receipts
                require(debits<=min(cash,initial-outstanding),"Capital envelope exceeded")
                outstanding+=debits;cash-=debits
                require(cash>=0 and 0<=outstanding<=initial,"Cash/holdings")
                min_cash=min(cash,min_cash);peak=max(peak,outstanding)
            require(outstanding==0 and cash==r["ending_cash_paise"]==initial+sums["contribution"] and
                    r["minimum_cash_paise"]==min_cash and r["peak_open_capital_paise"]==peak,"Cash summary")
            for total,k in (("total_bought_units","bought"),("sold_units","sold"),("expired_units","expired"),
                            ("capital_turnover_paise","capital"),("net_receipts_paise","proceeds"),
                            ("contribution_paise","contribution"),("stress_fixed_trades_contribution_paise","stress_contribution")):
                require(r[total]==sums[k],"Portfolio sum: "+total)
            for row,ref in zip(rows,reference,strict=True):
                require(all(row[k]==ref[k] for k in ("service_date","net_requests","rejected_requests","product_dates_with_rejections")),"Unpaired market sample")
                require(all(row[k]==byday[row["service_date"]][k] for k in ("bought","sold","expired","capital","proceeds","contribution","stress_contribution","blocked_coverage_upper_bound")),"Cohort accounting")
            denominator=sum(row["net_requests"] for row in rows)
            require(r["net_request_proxy"]==denominator and r["uncovered_request_proxy"]==denominator-sums["sold"] and
                    r["prebuy_request_coverage"]==(round(sums["sold"]/denominator,6) if denominator else None),"Coverage denominator")
            if mode!="history_ml":
                ml=horizon["strategies"]["history_ml"]["cohort_results"]
                deltas=[a["contribution"]-b["contribution"] for a,b in zip(ml,rows,strict=True)]
                require(deltas==horizon["paired_ml_minus_baselines_paise"][mode] and
                        sum(deltas)==horizon["paired_ml_comparison"][mode]["difference_paise"],"Paired differences")
    require(len(report["decisions"])==len(HORIZONS)*len(POLICIES)*count,"Decision records")
    return {"status":"reconciled","strategies":len(POLICIES),"horizons":len(HORIZONS),
            "cohorts_per_horizon":count,"decision_records":len(report["decisions"]),
            "settled_lots":trade_count,"commercial_validated":False,"execution_authorized":False}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path,nargs="?",default=Path("data/replay/h6-report.json"))
    args=parser.parse_args()
    print(json.dumps(verify(json.loads(args.report.read_text())),indent=2))
