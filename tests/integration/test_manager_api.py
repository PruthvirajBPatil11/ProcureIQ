import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from procure_iq.api.access import init_access
from procure_iq.api.main import create_app

ROOT=Path(__file__).resolve().parents[2]

class ManagerAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        shutil.copytree(ROOT/"datasets",self.root/"datasets")
        shutil.copytree(ROOT/"configs",self.root/"configs")
        private=self.root/".private";init_access(private)
        keys=json.loads((private/"credentials.json").read_text())
        self.planner=("planner",keys["planner"]);self.viewer=("viewer",keys["viewer"])
        self.app=create_app(self.root,test_mode=True,auth_mode="required",access_path=private/"access.json")
        self.app.state.manager_ledger.clock=lambda:datetime(2026,12,20,10,tzinfo=timezone.utc)
        self.c=TestClient(self.app)

    def post(self,path,body,auth=None):
        return self.c.post("/api/v2"+path,json=body,auth=auth or self.planner)

    def test_ui_and_role_safety(self):
        self.assertEqual(self.c.get("/manager").status_code,401)
        self.assertEqual(self.c.get("/manager",auth=self.viewer).status_code,200)
        self.assertEqual(self.c.get("/assets/manager.js",auth=self.viewer).status_code,200)
        self.assertEqual(self.post("/budget",{"request_id":"viewer-action-0001","budget":"10000"},self.viewer).status_code,403)
        self.assertFalse(self.c.get("/api/v2/summary",auth=self.viewer).json()["can_manage"])
        self.assertEqual(self.c.get("/",auth=self.viewer).status_code,200)
        self.assertEqual(self.c.get("/api/v1/status",auth=self.viewer).status_code,404)
        self.assertEqual(self.c.get("/api/v1/opportunities",auth=self.viewer).status_code,404)
        self.assertEqual(self.c.get("/assets/index.html",auth=self.viewer).status_code,404)
        self.assertEqual(self.post("/purchases",{}).status_code,404)

    def test_lifecycle_and_persistence(self):
        r=self.post("/budget",{"request_id":"init-budget-00001","budget":"100000"})
        self.assertEqual(r.status_code,201,r.text)
        body={"request_id":"buy-hotel-0000001","reference":"MAN-01","product_type":"hotel","city":"Goa",
              "supplier":"Demo supplier","product":"Hotel A","service_date":"2026-12-31","units":10,
              "unit_cost":"2000.00","ask":"3000.00"}
        request=body.pop("request_id")
        lot=self.app.state.manager_ledger.execute("purchase",body,"planner",request)["lot_id"]
        r=self.post("/inventory/"+lot+"/price",{"request_id":"price-change-00001","version":1,"ask":"3500","reason":"Price review"})
        self.assertEqual(r.status_code,200,r.text)
        r=self.post("/inventory/"+lot+"/settlements",{"request_id":"settlement-000001","version":2,"units":3,"unit_revenue":"3000","fees":"100","reason":"Settled demo sale"})
        self.assertEqual(r.status_code,200,r.text)
        s=self.c.get("/api/v2/summary",auth=self.viewer).json()
        self.assertEqual(s["available_cash_paise"],8_890_000)
        self.assertFalse(s["execution_authorized"])
        self.assertEqual(self.c.get("/api/v2/audit",auth=self.viewer).json()["total"],4)
        self.assertEqual(self.c.get("/api/v2/verify",auth=self.viewer).json()["status"],"verified")
        self.assertEqual(self.c.get("/api/v2/inventory?status=active",auth=self.viewer).json()["records"][0]["remaining"],7)

    def test_calendar_integrity_and_no_forecast(self):
        r=self.c.get("/api/v2/calendar?horizon=monthly&city=Ahmedabad",auth=self.planner)
        self.assertEqual(r.status_code,200)
        result=r.json()
        self.assertTrue(result["available"]);self.assertFalse(result["forecast_generated"])
        self.assertTrue(any(x["event"]=="International Kite Festival" for x in result["events"]))
        path=self.root/"datasets/india_market_calendar/v1/event_calendar.csv"
        with path.open("a") as f:f.write("bad")
        self.assertFalse(self.c.get("/api/v2/calendar",auth=self.planner).json()["available"])

    def test_validation_and_cross_origin(self):
        for b in ["1.001","-1",100000.0,"NaN"]:
            self.assertEqual(self.post("/budget",{"request_id":"invalid-budget-0001","budget":b}).status_code,422)
        self.assertEqual(self.c.post("/api/v2/budget",json={"request_id":"cross-origin-0001","budget":"10000"},auth=self.planner,headers={"Origin":"https://example.com"}).status_code,403)

    def test_buying_plan_api_and_atomic_approval(self):
        self.assertEqual(self.post("/budget",{"request_id":"init-budget-00001","budget":"100000"}).status_code,201)
        ctx=self.c.get("/api/v2/market-context?horizon=monthly",auth=self.viewer)
        self.assertEqual(ctx.status_code,200,ctx.text)
        self.assertEqual(len(ctx.json()["markers"]),15)
        data={"request_id":"generate-plan-0001","budget":"100000","horizon":"monthly",
              "minimum_lead_days":0,"city":"all","profile":"balanced"}
        self.assertEqual(self.post("/buying/plans",data,self.viewer).status_code,403)
        p=self.post("/buying/plans",data)
        self.assertEqual(p.status_code,201,p.text)
        plan=p.json();self.assertTrue(plan["positions"]);self.assertFalse(plan["execution_authorized"])
        path="/buying/plans/"+plan["plan_id"]+"/approve"
        for bad in [False,1,"true"]:
            self.assertEqual(self.post(path,{"request_id":"approve-plan-00001","confirmed":bad}).status_code,422)
        self.assertEqual(self.post(path,{"request_id":"approve-plan-00001","confirmed":True},self.viewer).status_code,403)
        self.assertEqual(self.post(path,{"request_id":"approve-plan-00001","confirmed":True,"units":999}).status_code,422)
        r=self.post(path,{"request_id":"approve-plan-00001","confirmed":True})
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()["capital_paise"],plan["metrics"]["capital_paise"])
        self.assertTrue(self.post(path,{"request_id":"approve-plan-00001","confirmed":True}).json()["replayed"])
        self.assertEqual(self.c.get("/api/v2/verify",auth=self.viewer).json()["status"],"verified")

    def test_ml_mode_api_and_approval(self):
        self.assertEqual(self.post("/budget",{"request_id":"init-budget-ml-001","budget":"100000"}).status_code,201)
        payload={"request_id":"ml-api-generate-001","budget":"100000","horizon":"monthly",
                 "city":"Goa","profile":"balanced","forecast_mode":"ml"}
        self.assertEqual(self.post("/buying/plans",payload,self.viewer).status_code,403)
        self.assertEqual(self.post("/buying/plans",payload|{"forecast_mode":"unknown"}).status_code,422)
        r=self.post("/buying/plans",payload)
        self.assertEqual(r.status_code,201,r.text)
        plan=r.json()
        self.assertEqual(plan["inputs"]["forecast_mode"],"ml")
        self.assertTrue(plan["positions"])
        self.assertTrue(all("ml_forecast" in p for p in plan["positions"]))
        self.assertFalse(plan["execution_authorized"])
        self.assertEqual(self.post("/buying/plans",payload|{"forecast_mode":"simulation"}).status_code,409)
        r=self.post("/buying/plans/"+plan["plan_id"]+"/explain",{"request_id":"ml-explain-test001"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(any("ML predicts gross demand" in x["text"] for row in r.json()["rows"] for x in row["sections"]))
        r=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"ml-api-approve-001","confirmed":True})
        self.assertEqual(r.status_code,201,r.text)
        self.assertFalse(r.json()["execution_authorized"])

    def test_advanced_mode_api_and_explanation(self):
        self.app.state.manager_ledger.clock=lambda:datetime(2026,12,23,8,tzinfo=timezone.utc)
        self.assertEqual(self.post("/budget",{"request_id":"h2-api-budget-001","budget":"100000"}).status_code,201)
        payload={"request_id":"h2-api-generate-001","budget":"100000","horizon":"quarterly",
                 "city":"all","profile":"balanced","forecast_mode":"advanced"}
        self.assertEqual(self.post("/buying/plans",payload,self.viewer).status_code,403)
        result=self.post("/buying/plans",payload)
        self.assertEqual(result.status_code,201,result.text)
        plan=result.json();self.assertTrue(plan["positions"])
        self.assertEqual(plan["inputs"]["forecast_mode"],"advanced")
        self.assertFalse(plan["commercial_forecast_validated"])
        path="/buying/plans/"+plan["plan_id"]
        response=self.post(path+"/explain",{"request_id":"h2-api-explain-001"})
        self.assertEqual(response.status_code,200,response.text)
        self.assertTrue(any("History-based ML" in x["text"] for row in response.json()["rows"] for x in row["sections"]))
        receipt=self.post(path+"/approve",{"request_id":"h2-api-approve-001","confirmed":True})
        self.assertEqual(receipt.status_code,201,receipt.text)
        self.assertFalse(receipt.json()["execution_authorized"])
        self.assertEqual(self.c.get("/api/v2/verify",auth=self.viewer).json()["status"],"verified")

    def test_automatic_manager_workflow_all_horizons(self):
        """The manager submits the full workflow with no technical switches."""
        from procure_iq.manager import suppliers
        ledger=self.app.state.manager_ledger
        ledger.clock=lambda:datetime(2026,12,23,8,tzinfo=timezone.utc)
        self.assertEqual(self.post("/budget",{"request_id":"manager-auto-budget01","budget":"1000000"}).status_code,201)
        initial_cash=ledger.summary()["available_cash_paise"]
        total_positions=0
        approved_plan=None
        for horizon in ("weekly","monthly","quarterly","yearly"):
            r=self.post("/buying/plans",{
                "request_id":"manager-auto-"+horizon+"-01","budget":"1000000","horizon":horizon,
                "city":"all","profile":"balanced","forecast_mode":"advanced",
                "event_sensitivity":True,"supplier_strategy":True,"minimum_lead_days":0})
            self.assertEqual(r.status_code,201,(horizon,r.text))
            plan=r.json()
            self.assertEqual(plan["inputs"]["forecast_mode"],"advanced")
            self.assertTrue(plan["inputs"]["event_sensitivity"])
            self.assertTrue(plan["inputs"]["supplier_strategy"])
            self.assertEqual(plan["supplier_quote_status"],"mock_only")
            self.assertFalse(plan["execution_authorized"])
            self.assertFalse(plan["commercial_forecast_validated"])
            self.assertEqual(plan["event_snapshot"]["events"],[])
            self.assertEqual(ledger.summary()["available_cash_paise"],initial_cash)
            self.assertLessEqual(plan["metrics"]["capital_paise"],100000000)
            self.assertTrue(plan["portfolio_risk"]["eligible"])
            self.assertEqual(plan["metrics"]["expected_contribution_paise"],plan["no_event_same_lots"]["expected_contribution_paise"])
            for pos in plan["positions"]:
                self.assertIn("history_forecast",pos)
                self.assertTrue(suppliers.feasible(pos["supplier_quote"],pos["units"]))
                self.assertEqual(pos["purchase_strategy"]["recommended_ask_paise"],pos["ask_paise"])
                self.assertEqual(pos["event_sensitivity"]["uplift_pct"],0)
                total_positions+=1
            if plan["positions"]:approved_plan=plan
        self.assertGreater(total_positions,0)
        self.assertIsNotNone(approved_plan)
        receipt=self.post("/buying/plans/"+approved_plan["plan_id"]+"/approve",
                          {"request_id":"manager-auto-approve01","confirmed":True})
        self.assertEqual(receipt.status_code,201,receipt.text)
        self.assertFalse(receipt.json()["execution_authorized"])
        self.assertEqual(ledger.summary()["available_cash_paise"],
                         initial_cash-approved_plan["metrics"]["capital_paise"])
        self.assertEqual(ledger.verify_journal()["status"],"verified")

    def test_live_context_filters_and_counts_without_claiming_completeness(self):
        from datetime import date, timedelta
        from unittest.mock import patch
        from procure_iq.agents.live_feed.contracts import Signal
        from procure_iq.agents.live_feed.store import DB_RELATIVE, append_batch, latest
        now=datetime(2026,12,20,10,tzinfo=timezone.utc)
        def make(city,source,day,priority="event_review"):
            return Signal(provider="predicthq",source_id=source,city=city,title="Mock "+source,
                          category="conferences",starts=day,ends=day,priority=priority,reason="fixture",
                          source_reference="https://docs.predicthq.com/api/events/search-events")
        path=self.root/DB_RELATIVE
        append_batch(path,"predicthq","Bengaluru",now,"ok",[
            make("Bengaluru","one",date(2026,12,24)),
            make("Bengaluru","two",date(2026,12,25),"monitor"),
            make("Bengaluru","far",date(2027,2,1))])
        append_batch(path,"predicthq","Goa",now-timedelta(days=2),"ok",[
            make("Goa","old",date(2026,12,24))])
        with patch("procure_iq.api.main.latest_live_feed",side_effect=lambda path,settings,**kw:latest(path,settings,now=now,**kw)):
            r=self.c.get("/api/v2/live-context?horizon=weekly&limit=1",auth=self.viewer)
            self.assertEqual(r.status_code,200,r.text)
            x=r.json();self.assertEqual(x["total"],3)
            self.assertEqual(x["fresh_review_count"],1)
            self.assertEqual(x["review_cities"],["Bengaluru"])
            self.assertEqual(x["fresh_successful_scopes"],1)
            self.assertEqual(x["records"][0]["source_id"],"one")
            self.assertFalse(x["forecasts_modified"])
            p=self.c.get("/api/v2/live-context?horizon=weekly&offset=2&limit=1",auth=self.viewer).json()
            self.assertTrue(p["records"][0]["stale"])

    def test_performance_and_focus_date(self):
        empty=self.c.get("/api/v2/performance",auth=self.viewer).json()
        self.assertEqual(empty["learning"]["eligible_closed_lots"],0)
        self.assertIsNone(empty["metrics"]["contribution_mae_paise"])
        self.assertEqual(self.post("/performance/explain",{}).status_code,404)
        self.assertEqual(self.post("/budget",{"request_id":"init-focus-budget1","budget":"100000"}).status_code,201)
        payload={"request_id":"focused-plan-test01","budget":"100000","horizon":"monthly",
                 "profile":"balanced","city":"all","minimum_lead_days":0,"focus_date":"2027-01-01"}
        invalid=self.post("/buying/plans",payload|{"request_id":"focused-plan-invalid","focus_date":"2027-05-01"})
        self.assertEqual(invalid.status_code,422,invalid.text)
        response=self.post("/buying/plans",payload);self.assertEqual(response.status_code,201,response.text)
        plan=response.json();self.assertTrue(plan["positions"])
        self.assertTrue(all(p["service_date"]=="2027-01-01" for p in plan["positions"]))
        valid=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"approve-focus-test01","confirmed":True})
        self.assertEqual(valid.status_code,201,valid.text)
        self.assertEqual(self.c.get("/api/v2/verify",auth=self.viewer).json()["status"],"verified")

    def test_catalog_and_explanation_api(self):
        import os
        from unittest.mock import patch
        from datetime import date
        from procure_iq.agents.live_feed.contracts import Signal
        from procure_iq.agents.live_feed.store import DB_RELATIVE, append_batch, latest
        result=self.c.get("/api/v2/hotel-catalog",auth=self.viewer)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["count"],45)
        self.assertEqual(self.post("/budget",{"request_id":"catalog-budget-0001","budget":"1000000"}).status_code,201)
        now=datetime(2026,12,20,10,tzinfo=timezone.utc)
        event=Signal(provider="predicthq",source_id="test-groq-date",city="Goa",title="Fixture Goa event",
            category="conferences",starts=date(2026,12,25),ends=date(2026,12,25),priority="event_review",
            reason="fixture",source_reference="https://docs.predicthq.com/api/events/search-events")
        append_batch(self.root/DB_RELATIVE,"predicthq","Goa",now,"ok",[event])
        with patch("procure_iq.api.main.latest_live_feed",side_effect=lambda path,settings,**kw:latest(path,settings,now=now,**kw)):
            res=self.post("/buying/plans",{"request_id":"catalog-plan-00001","budget":"1000000","horizon":"monthly",
                "profile":"balanced","city":"Goa","focus_date":"2026-12-25"})
        self.assertEqual(res.status_code,201,res.text)
        plan=res.json();self.assertTrue(plan["positions"])
        self.assertTrue(any(e["event"]=="Fixture Goa event" and e["date_status"]=="provider_reported"
               for c in plan["positions"] for e in c["festival_context"]))
        path="/buying/plans/"+plan["plan_id"]+"/explain"
        with patch.dict(os.environ,{"GROQ_API_KEY":""}):
            result=self.post(path,{"request_id":"explain-test-0001"})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["mode"],"verified_plain_language")
            self.assertEqual(self.post(path,{"request_id":"explain-test-0002"},self.viewer).status_code,403)
        self.assertEqual(self.c.get("/api/v2/buying/plans/"+plan["plan_id"],auth=self.planner).json()["plan_hash"],plan["plan_hash"])


    def test_h3_live_sensitivity_audited_and_provider_change_rejected(self):
        from datetime import date,timedelta
        from unittest.mock import patch
        from procure_iq.agents.live_feed.contracts import Signal
        from procure_iq.agents.live_feed.store import DB_RELATIVE,append_batch,latest
        now=datetime(2026,12,23,8,tzinfo=timezone.utc)
        self.app.state.manager_ledger.clock=lambda:now
        path=self.root/DB_RELATIVE
        r=Signal(provider="predicthq",source_id="h3-fixture",city="Chandigarh",title="Fixture conference",category="conferences",
            starts=date(2027,1,28),ends=date(2027,1,28),priority="event_review",reason="fixture",provider_rank=95,
            source_reference="https://docs.predicthq.com/api/events/search-events")
        append_batch(path,"predicthq","Chandigarh",now-timedelta(minutes=1),"ok",[r])
        self.assertEqual(self.post("/budget",{"request_id":"h3-budget-request","budget":"1000000"}).status_code,201)
        payload={"request_id":"h3-live-plan-00001","budget":"1000000","horizon":"quarterly","city":"Chandigarh","profile":"balanced","forecast_mode":"advanced",
            "focus_date":"2027-01-28","event_sensitivity":True}
        with patch("procure_iq.api.main.latest_live_feed",side_effect=lambda path,settings,**kw:latest(path,settings,now=now,**kw)):
            plan_response=self.post("/buying/plans",payload)
            self.assertEqual(plan_response.status_code,201,plan_response.text)
            plan=plan_response.json()
            self.assertTrue(plan["positions"])
            self.assertEqual(plan["event_snapshot"]["status"],"eligible")
            self.assertGreater(plan["ranked_opportunity_count"],0)
            self.assertTrue(any(c["event_sensitivity"]["uplift_pct"]==10 for c in plan["positions"]))
            self.assertGreater(plan["no_event_same_lots"]["objective_paise"],0)
            self.assertGreaterEqual(plan["metrics"]["expected_contribution_paise"],plan["no_event_same_lots"]["expected_contribution_paise"])
            self.assertEqual(plan["metrics"]["capital_paise"],plan["no_event_same_lots"]["capital_paise"])
            self.assertEqual(plan["metrics"]["cvar_paise"],plan["no_event_same_lots"]["cvar_paise"])
            self.assertFalse(plan["execution_authorized"])
            # Changed provider snapshot must fail closed even with valid plan hash.
            append_batch(path,"predicthq","Chandigarh",now,"ok",[])
            fail=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"h3-approve-request1","confirmed":True})
            self.assertEqual(fail.status_code,409,fail.text)
            self.assertIn("Live event evidence",fail.text)
            self.assertEqual(self.c.get("/api/v2/summary",auth=self.viewer).json()["available_cash_paise"],100000000)

    def test_h3_opt_in_success_and_no_event_gate(self):
        from datetime import date,timedelta
        from unittest.mock import patch
        from procure_iq.agents.live_feed.contracts import Signal
        from procure_iq.agents.live_feed.store import DB_RELATIVE,append_batch,latest
        now=datetime(2026,12,23,8,tzinfo=timezone.utc)
        self.app.state.manager_ledger.clock=lambda:now
        path=self.root/DB_RELATIVE
        r=Signal(provider="predicthq",source_id="h3-fixture",city="Chandigarh",title="Fixture conference",category="conferences",
            starts=date(2027,1,28),ends=date(2027,1,28),priority="event_review",reason="fixture",provider_rank=95,
            source_reference="https://docs.predicthq.com/api/events/search-events")
        append_batch(path,"predicthq","Chandigarh",now-timedelta(minutes=1),"ok",[r])
        self.assertEqual(self.post("/budget",{"request_id":"h3-budget-request","budget":"1000000"}).status_code,201)
        payload={"request_id":"h3-live-plan-00002","budget":"1000000","horizon":"quarterly","city":"Chandigarh","profile":"balanced",
                 "forecast_mode":"advanced","focus_date":"2027-01-28","event_sensitivity":True}
        with patch("procure_iq.api.main.latest_live_feed",side_effect=lambda path,settings,**kw:latest(path,settings,now=now,**kw)):
            self.assertEqual(self.post("/buying/plans",payload|{"forecast_mode":"simulation"}).status_code,422)
            result=self.post("/buying/plans",payload)
            self.assertEqual(result.status_code,201,result.text)
            plan=result.json()
            self.assertTrue(plan["positions"])
            receipt=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"h3-approve-request2","confirmed":True})
            self.assertEqual(receipt.status_code,201,receipt.text)
            self.assertFalse(receipt.json()["execution_authorized"])
            self.assertEqual(self.c.get("/api/v2/verify",auth=self.viewer).json()["status"],"verified")

    def test_h4_mock_quotes_expire_and_requote_approval(self):
        from datetime import timedelta
        from procure_iq.manager import suppliers
        now=datetime(2026,12,23,8,tzinfo=timezone.utc)
        ledger=self.app.state.manager_ledger
        ledger.clock=lambda:now
        self.assertEqual(self.post("/budget",{"request_id":"h4-budget-request","budget":"1000000"}).status_code,201)
        payload={"request_id":"h4-plan-request01","budget":"1000000","horizon":"yearly","city":"all",
                 "profile":"balanced","forecast_mode":"advanced","supplier_strategy":True}
        self.assertEqual(self.post("/buying/plans",payload|{"supplier_strategy":"true"}).status_code,422)
        self.assertEqual(self.post("/buying/plans",payload|{"supplier_quote":{"unit_cost_paise":1}}).status_code,422)
        result=self.post("/buying/plans",payload)
        self.assertEqual(result.status_code,201,result.text)
        plan=result.json()
        self.assertTrue(plan["positions"])
        self.assertEqual(plan["supplier_quote_status"],"mock_only")
        self.assertGreater(plan["supplier_review"]["counts"]["quoted_products"],0)
        for pos in plan["positions"]:
            self.assertTrue(suppliers.feasible(pos["supplier_quote"],pos["units"]))
            self.assertEqual(pos["unit_cost_paise"],pos["supplier_quote"]["unit_cost_paise"])
            self.assertEqual(pos["ask_paise"],pos["purchase_strategy"]["recommended_ask_paise"])
            self.assertLessEqual(pos["unit_cost_paise"],pos["purchase_strategy"]["max_acquisition_paise"])
        self.assertEqual(ledger.summary()["available_cash_paise"],100000000)
        # Provider withdrawal within the same valid time window must also
        # block approval without consuming cash or issuing a supplier purchase.
        from unittest.mock import patch
        with patch.object(suppliers.MockSupplier,"quote",return_value=None):
            changed=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"h4-changed-request","confirmed":True})
            self.assertEqual(changed.status_code,409,changed.text)
            self.assertIn("changed",changed.text)
            self.assertEqual(ledger.summary()["available_cash_paise"],100000000)
        ledger.clock=lambda:now+timedelta(minutes=30)
        expired=self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"h4-expired-request","confirmed":True})
        self.assertEqual(expired.status_code,409,expired.text)
        self.assertIn("expired",expired.text)
        self.assertEqual(ledger.summary()["available_cash_paise"],100000000)
        fresh=self.post("/buying/plans",payload|{"request_id":"h4-plan-request02"})
        self.assertEqual(fresh.status_code,201,fresh.text)
        plan=fresh.json();self.assertTrue(plan["positions"])
        endpoint="/buying/plans/"+plan["plan_id"]+"/approve"
        r=self.post(endpoint,{"request_id":"h4-approved-request","confirmed":True})
        self.assertEqual(r.status_code,201,r.text)
        self.assertFalse(r.json()["execution_authorized"])
        self.assertEqual(ledger.summary()["available_cash_paise"],100000000-plan["metrics"]["capital_paise"])
        self.assertEqual(ledger.verify_journal()["status"],"verified")
        self.assertEqual(self.c.get("/api/v2/performance",auth=self.viewer).status_code,200)
        ledger.clock=lambda:now+timedelta(hours=1)
        replay=self.post(endpoint,{"request_id":"h4-approved-replay","confirmed":True})
        self.assertTrue(replay.json()["replayed"])

    def test_h5_all_open_inventory_blocks_even_outside_target_scope(self):
        ledger=self.app.state.manager_ledger
        self.assertEqual(self.post("/budget",{"request_id":"h5-budget-api-001","budget":"1000000"}).status_code,201)
        held=ledger.execute("purchase",{"reference":"H5 held outside horizon","product_type":"hotel","city":"Pune","origin":None,
              "supplier":"Manual Pune","product":"Manual room","service_date":"2027-10-01","units":20,"unit_cost":"5000",
              "ask":"7000"},"planner","h5-held-api-00001")
        data={"budget":"100000","horizon":"monthly","city":"Goa","profile":"balanced","request_id":"h5-blocked-api-001"}
        res=self.post("/buying/plans",data)
        self.assertEqual(res.status_code,201,res.text);plan=res.json();r=plan["portfolio_risk"]
        self.assertEqual(r["existing_capital_paise"],10000000)
        self.assertEqual(r["before"]["cvar_paise"],10000000)
        self.assertEqual(r["envelope_paise"],20000000)
        self.assertEqual(r["combined_cvar_limit_paise"],2000000)
        self.assertEqual(plan["solver_status"],"existing_portfolio_limit_breach")
        self.assertEqual(plan["positions"],[])
        self.assertEqual(r["valuation_counts"],{"no_verified_forecast":1})
        self.assertEqual(self.post("/buying/plans/"+plan["plan_id"]+"/approve",{"request_id":"h5-denied-api-001","confirmed":True}).status_code,409)
        self.assertEqual(ledger.summary()["available_cash_paise"],90000000)
        ledger.execute("settle_sale",{"lot_id":held["lot_id"],"version":1,"units":20,"unit_revenue":"5000",
              "fees":"0","reason":"synthetic fixture closure"},"planner","h5-close-api-00001")
        fresh=self.post("/buying/plans",data|{"city":"all","request_id":"h5-released-api-01"})
        self.assertEqual(fresh.status_code,201,fresh.text)
        self.assertEqual(fresh.json()["portfolio_risk"]["existing_capital_paise"],0)
        self.assertTrue(fresh.json()["positions"])
        self.assertTrue(fresh.json()["portfolio_risk"]["eligible"])

    def test_h5_approval_recomputes_risk_even_if_plan_checksum_rewritten(self):
        from procure_iq.manager.buying import digest
        from procure_iq.manager.ledger import canonical
        ledger=self.app.state.manager_ledger
        self.assertEqual(self.post("/budget",{"request_id":"h5-budget-tamper-01","budget":"100000"}).status_code,201)
        data={"budget":"100000","horizon":"monthly","city":"all","profile":"balanced","request_id":"h5-plan-tamper-001"}
        result=self.post("/buying/plans",data);self.assertEqual(result.status_code,201,result.text)
        p=result.json();self.assertTrue(p["positions"])
        with ledger.transaction(write=True) as db:
            db.execute("DROP TRIGGER buying_plans_no_update")
            p["portfolio_risk"]["combined_cvar_limit_paise"]+=1
            p.pop("plan_hash");p["plan_hash"]=digest(p)
            db.execute("UPDATE buying_plans SET payload=? WHERE id=?",(canonical(p),p["plan_id"]))
        failed=self.post("/buying/plans/"+p["plan_id"]+"/approve",{"request_id":"h5-tamper-approval","confirmed":True})
        self.assertEqual(failed.status_code,409,failed.text)
        self.assertIn("independent approval audit",failed.text)
        self.assertEqual(ledger.summary()["available_cash_paise"],10000000)
        # An immutable H4-era draft without risk evidence also cannot bypass H5.
        with ledger.transaction(write=True) as db:
            p.pop("portfolio_risk");p.pop("plan_hash");p["plan_hash"]=digest(p)
            db.execute("UPDATE buying_plans SET payload=? WHERE id=?",(canonical(p),p["plan_id"]))
        old=self.post("/buying/plans/"+p["plan_id"]+"/approve",{"request_id":"h5-legacy-approval","confirmed":True})
        self.assertEqual(old.status_code,409,old.text)
        self.assertIn("Portfolio risk policy changed",old.text)
