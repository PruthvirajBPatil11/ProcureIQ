"""Reproduce H4 fixed-date evidence without credentials or live supplier calls."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from procure_iq.manager.buying import BuyingEngine
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.ledger import Ledger

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)


def main():
    with TemporaryDirectory() as tmp:
        ledger=Ledger(Path(tmp)/"ledger.sqlite3",lambda:NOW)
        ledger.execute("initialize",{"budget":"1000000"},"planner","h4-eval-budget-01")
        engine=BuyingEngine(ledger,CalendarReview(ROOT/"datasets/india_market_calendar/v1"),
                            ROOT/"configs/manager_buying.json")
        output={"as_of":NOW.isoformat(),"budget_paise":100000000,
                "provenance":"synthetic-trained ML and mock quotes, not commercial results",
                "execution_authorized":False,"horizons":[],"other_engines":[]}
        for horizon in ("weekly","monthly","quarterly","yearly"):
            plan=engine.generate("1000000",horizon,0,"all","balanced","planner",
                     "h4-fixture-"+horizon,forecast_mode="advanced",supplier_strategy=True)
            output["horizons"].append({"horizon":horizon,"solver_status":plan["solver_status"],
                "candidate_count":plan["candidate_count"],"selected_lots":len(plan["positions"]),
                "capital_paise":plan["metrics"]["capital_paise"],
                "expected_contribution_paise":plan["metrics"]["expected_contribution_paise"],
                "cvar_paise":plan["metrics"]["cvar_paise"],
                "review_counts":plan["supplier_review"]["counts"],
                "deferred_product_count":plan["supplier_review"]["deferred_product_count"]})
            if horizon in ("quarterly","yearly") and plan["positions"] and "selected_example" not in output:
                row=plan["positions"][0];output["selected_example"]={k:row[k] for k in
                    ("product","service_date","units","unit_cost_paise","ask_paise","supplier_quote","purchase_strategy")}
            if horizon=="yearly":last=plan
        for mode in ("simulation","ml"):
            plan=engine.generate("1000000","monthly",0,"Chandigarh","balanced","planner",
                                 "h4-fixture-"+mode,forecast_mode=mode,supplier_strategy=True)
            output["other_engines"].append({"engine":mode,"selected_lots":len(plan["positions"]),
                        "capital_paise":plan["metrics"]["capital_paise"],
                        "counts":plan["supplier_review"]["counts"]})
        if last["positions"]:
            result=engine.approve(last["plan_id"],"planner","h4-fixture-approve")
            output["approval_verified"]=ledger.verify_journal()["status"]=="verified"
            output["approved_capital_paise"]=result["capital_paise"]
        else:output["approval_verified"]=False
        print(json.dumps(output,indent=2,ensure_ascii=True,sort_keys=True))


if __name__=="__main__":main()
