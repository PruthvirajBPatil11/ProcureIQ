"""Reproducible, offline H3 event demonstration using a mock provider record."""
import json
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from procure_iq.agents.live_feed.contracts import Signal,load_settings
from procure_iq.agents.live_feed.store import append_batch,latest
from procure_iq.manager import opportunities as h3
from procure_iq.manager.buying import BuyingEngine
from procure_iq.manager.calendar import CalendarReview,range_end
from procure_iq.manager.ledger import Ledger

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)
CITY="Chandigarh"
SERVICE=date(2027,1,28)


def main():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        ledger=Ledger(root/"ledger.sqlite3",clock=lambda:NOW)
        ledger.execute("initialize",{"budget":"1000000"},"planner","h3-fixture-budget-01")
        engine=BuyingEngine(ledger,CalendarReview(ROOT/"datasets/india_market_calendar/v1"),ROOT/"configs/manager_buying.json")
        signal=Signal(provider="predicthq",source_id="offline-fixture-001",city=CITY,title="Synthetic fixture conference",
            category="conferences",starts=SERVICE,ends=SERVICE,priority="event_review",reason="fixture, not a real event",
            provider_rank=95,source_reference=h3.SOURCE)
        path=root/"feed.sqlite3"
        append_batch(path,"predicthq",CITY,NOW-timedelta(minutes=1),"ok",[signal])
        feed=latest(path,load_settings(ROOT/"configs/live_events.yaml"),now=NOW,city=CITY,provider="predicthq",limit=100)
        snapshot=h3.snapshot(feed,NOW,NOW.date(),range_end(NOW.date(),"quarterly"),CITY)
        p=engine.generate("1000000","quarterly",0,CITY,"balanced","planner","h3-fixture-plan-0001",
             focus_date=SERVICE.isoformat(),forecast_mode="advanced",event_sensitivity=True,event_snapshot=snapshot)
        receipt=engine.approve(p["plan_id"],"planner","h3-fixture-approval",snapshot)
        result={"provenance":"offline synthetic provider fixture, not a live event or commercial result",
          "as_of":NOW.isoformat(),"focus_date":SERVICE.isoformat(),"city":CITY,"budget_paise":100000000,
          "candidate_count":p["candidate_count"],"eligible_option_count":p["eligible_option_count"],
          "ranked_opportunity_count":p["ranked_opportunity_count"],"selected_lots":len(p["positions"]),
          "event_matches":len(snapshot["events"]),"solver_status":p["solver_status"],
          "capital_paise":p["metrics"]["capital_paise"],
          "expected_contribution_paise":p["metrics"]["expected_contribution_paise"],
          "no_event_same_lots_expected_contribution_paise":p["no_event_same_lots"]["expected_contribution_paise"],
          "cvar_paise":p["metrics"]["cvar_paise"],"no_event_cvar_paise":p["no_event_same_lots"]["cvar_paise"],
          "selected":[{"product":r["product"],"units":r["units"],"event_uplift_pct":r["event_sensitivity"]["uplift_pct"],
                       "opportunity_rank":r["opportunity"]["rank"],"stockout_probability":r["opportunity"]["future_stockout_probability"]}
                      for r in p["positions"]],
          "simulated_approval_verified":ledger.verify_journal()["status"]=="verified",
          "execution_authorized":receipt["execution_authorized"]}
        print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__":main()
