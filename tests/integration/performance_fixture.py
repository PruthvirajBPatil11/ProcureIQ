"""Reproducible feedback experiment. Uses isolated temporary SQLite; no real data changes."""
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from procure_iq.manager.ledger import Ledger, as_rupees
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.buying import BuyingEngine
from procure_iq.manager.performance import performance_report

ROOT=Path(__file__).resolve().parents[2]


def run_experiment(weeks=13):
    start=datetime(2026,12,20,8,tzinfo=timezone.utc)
    clock=[start]
    with TemporaryDirectory() as tmp:
        ledger=Ledger(Path(tmp)/"experiment.sqlite3",lambda:clock[0])
        engine=BuyingEngine(ledger,CalendarReview(ROOT/"datasets/india_market_calendar/v1"),ROOT/"configs/manager_buying.json")
        ledger.execute("initialize",{"budget":"1000000"},"planner","initialize-demo-0001")
        initial=performance_report(ledger)
        cycles=[]; counts=Counter();adjusted_selected=0
        for i in range(weeks):
            t=start+timedelta(days=i*8);clock[0]=t
            p=engine.generate("200000","weekly",0,"Goa","aggressive","planner",f"generate-step4-{i:04d}")
            if not p["positions"]:
                cycles.append({"decision_date":p["as_of_ist"],"positions":0,"solver_status":p["solver_status"],
                               "eligible_training_lots":p["learning_snapshot"]["eligible_closed_lots"]})
                continue
            r=engine.approve(p["plan_id"],"planner",f"approval-step4-{i:04d}")
            adjusted=sum(c["learning"]["demand_pct"]<100 or c["learning"]["net_price_pct"]<100 for c in p["positions"])
            adjusted_selected+=adjusted
            cycles.append({"decision_date":p["as_of_ist"],"positions":len(p["positions"]),"adjusted_positions":adjusted,
                           "eligible_training_lots":p["learning_snapshot"]["eligible_closed_lots"],
                           "capital_paise":p["metrics"]["capital_paise"],"cvar_paise":p["metrics"]["cvar_paise"],
                           "risk_limit_paise":p["metrics"]["risk_limit_paise"],
                           "cohorts":[{"cohort":c["learning"]["cohort"],"demand_pct":c["learning"]["demand_pct"],
                                       "net_price_pct":c["learning"]["net_price_pct"]} for c in p["positions"]]})
            # Deliberately adverse, controlled settlement rule (not a real market).
            # Record half (rounded down, at least one) at 105% of acquisition cost;
            # expire every remaining unit after the service period.
            clock[0]=t+timedelta(days=7)
            for j,(lot,pos) in enumerate(zip(r["lot_ids"],p["positions"],strict=True)):
                qty=max(1,pos["units"]//2)
                ledger.execute("settle_sale",{"lot_id":lot,"version":1,"reason":"Controlled adverse simulation",
                     "units":qty,"unit_revenue":as_rupees(pos["unit_cost_paise"]*105//100),"fees":"0"},
                     "planner",f"settle-step4-{i:04d}-{j}")
                ledger.execute("expire",{"lot_id":lot,"version":2,"reason":"Controlled simulated expiry"},
                    "planner",f"expire-step4-{i:04d}-{j}")
                counts[pos["learning"]["cohort"]]+=1
        final=performance_report(ledger,limit=50)
        return {"mode":"controlled_adverse_simulation_only","schedule_start":start.isoformat(),
                "cycles":cycles,"initial_eligible_lots":initial["learning"]["eligible_closed_lots"],
                "adjusted_purchased_lots":adjusted_selected,"closed_cohort_counts":dict(counts),
                "final_metrics":final["metrics"],"learning":final["learning"],"shadow":final["shadow"],
                "mature_cohorts":final["mature_cohorts"],"ledger_verification":ledger.verify_journal(),
                "commercial_forecast_validated":False,"execution_authorized":False}

if __name__=="__main__":print(json.dumps(run_experiment(),indent=2,ensure_ascii=False))
