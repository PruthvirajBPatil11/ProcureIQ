"""Offline portfolio fixture: compare the same new budget with/without holdings."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from procure_iq.manager.buying import BuyingEngine
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.ledger import Ledger,as_rupees

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)


def engine(path,budget):
    ledger=Ledger(path,lambda:NOW)
    ledger.execute("initialize",{"budget":budget},"planner","h5-fixture-initialize")
    return ledger,BuyingEngine(ledger,CalendarReview(ROOT/"datasets/india_market_calendar/v1"),ROOT/"configs/manager_buying.json")


def summarize(plan):
    p=plan["portfolio_risk"]
    return {"status":plan["solver_status"],"selected_lots":len(plan["positions"]),
        "new_budget_paise":p["new_budget_paise"],"existing_open_lots":p["open_lot_count"],
        "existing_capital_paise":p["existing_capital_paise"],"new_capital_paise":p["new_capital_paise"],
        "combined_capital_paise":p["combined_capital_paise"],"cash_after_paise":p["cash_after_paise"],
        "existing_cvar_paise":p["before"]["cvar_paise"],"combined_cvar_paise":p["after_no_event"]["cvar_paise"],
        "combined_cvar_limit_paise":p["combined_cvar_limit_paise"],
        "stress_before_paise":p["before_stress_worst_loss_paise"],
        "stress_after_paise":p["after_stress_worst_loss_paise"],"stress_limit_paise":p["combined_stress_limit_paise"],
        "expected_new_contribution_paise":plan["metrics"]["expected_contribution_paise"],
        "no_event_incremental_objective_paise":p["incremental_no_event_objective_paise"],
        "preexisting_breaches":p["preexisting_breaches"],"violations":p["violations"],
        "valuation_counts":p["valuation_counts"],"snapshot_hash":p["snapshot_hash"]}


def main():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        ledger,buy=engine(root/"portfolio.sqlite3","1000000")
        def plan(e,budget,request):
            return e.generate(budget,"yearly",0,"all","balanced","planner",request,
                              forecast_mode="advanced",supplier_strategy=True)
        first=plan(buy,"1000000","h5-fixture-first-plan")
        if not first["positions"]:raise RuntimeError("Fixture no first purchase")
        receipt=buy.approve(first["plan_id"],"planner","h5-fixture-first-approval")
        actual=ledger.summary()["available_cash_paise"]
        new_budget=min(30_000_000,actual)
        amount=as_rupees(new_budget)
        _,control=engine(root/"control.sqlite3",as_rupees(actual))
        without=plan(control,amount,"h5-fixture-no-holdings")
        with_existing=plan(buy,amount,"h5-fixture-with-holdings")
        result={"as_of":NOW.isoformat(),"provenance":"synthetic-trained forecast, mock quotes and deterministic stress assumptions",
                "execution_authorized":False,"initial_approved":summarize(first),
                "initial_approval_journal_verified":ledger.verify_journal()["status"]=="verified",
                "same_budget_control":summarize(without),"same_budget_with_holdings":summarize(with_existing)}
        # An unchanged total envelope is a separate example of incremental
        # risk allocation, not a recommendation to increase budget.
        full_cash=plan(buy,as_rupees(actual),"h5-fixture-full-envelope")
        result["full_cash_envelope_with_holdings"]=summarize(full_cash)
        if full_cash["positions"]:
            buy.approve(full_cash["plan_id"],"planner","h5-fixture-second-approval")
            result["second_approval_journal_verified"]=ledger.verify_journal()["status"]=="verified"
        else:result["second_approval_journal_verified"]=None
        result["final_cash_paise"]=ledger.summary()["available_cash_paise"]
        result["initial_receipt_capital_paise"]=receipt["capital_paise"]
        print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__":main()
