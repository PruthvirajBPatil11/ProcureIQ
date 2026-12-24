"""Standalone startup, data migration and consolidated notifications."""
from datetime import datetime,date,timezone,timedelta
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from procure_iq.api.main import create_app
from procure_iq.cli import import_ledger
from procure_iq.manager.ledger import Ledger
from procure_iq.manager.buying import BuyingEngine
from procure_iq.manager.calendar import CalendarReview
from procure_iq.agents.live_feed.store import append_batch, DB_RELATIVE, latest
from procure_iq.agents.live_feed.contracts import Signal
ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,12,20,10,tzinfo=timezone.utc)

class CleanProductTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        shutil.copytree(ROOT/"datasets",self.root/"datasets")
        shutil.copytree(ROOT/"configs",self.root/"configs")
    def start(self):
        app=create_app(self.root,test_mode=True,auth_mode="required")
        app.state.manager_ledger.clock=lambda:NOW
        auth=("planner",json.loads((self.root/"data/manager/access/credentials.json").read_text())["planner"])
        return app,TestClient(app),auth

    def test_fresh_start_persists_credentials_and_no_legacy_assets(self):
        app,c,auth=self.start()
        self.assertEqual(c.get("/ready").status_code,200)
        self.assertEqual(c.get("/").status_code,401)
        page=c.get("/",auth=auth)
        self.assertEqual(page.status_code,200)
        self.assertNotIn("Legacy",page.text)
        self.assertNotIn("Market replay",page.text)
        self.assertEqual(c.get("/api/v1/status",auth=auth).status_code,404)
        self.assertEqual(c.get("/assets/index.html",auth=auth).status_code,404)
        self.assertEqual(c.post("/api/v2/budget",json={"budget":"100000","request_id":"setup-product-0001"},auth=auth).status_code,201)
        _,other,other_auth=self.start()
        self.assertEqual(auth,other_auth)
        self.assertEqual(other.get("/api/v2/summary",auth=auth).json()["available_cash_paise"],10_000_000)

    def test_combined_event_stream_with_and_without_live_feed(self):
        app,c,auth=self.start()
        r=c.get("/api/v2/signals?horizon=monthly&limit=3",auth=auth).json()
        self.assertTrue(r["calendar_available"]);self.assertEqual(r["fresh_scopes"],0)
        self.assertEqual(r["scopes"],15);self.assertTrue(r["records"])
        path=self.root/DB_RELATIVE
        event=Signal(provider="predicthq",source_id="sample",city="Bengaluru",title="Test event",
            category="conferences",starts=date(2026,12,24),ends=date(2026,12,24),priority="event_review",
            reason="fixture",source_reference="https://docs.predicthq.com/api/events/search-events")
        append_batch(path,"predicthq","Bengaluru",NOW,"ok",[event])
        with patch("procure_iq.api.main.latest_live_feed",side_effect=lambda path,settings,**kw:latest(path,settings,now=NOW,**kw)):
            result=c.get("/api/v2/signals?horizon=weekly&city=Bengaluru&limit=50",auth=auth).json()
            self.assertEqual(result["fresh_scopes"],1)
            self.assertIn("Bengaluru",result["event_cities"])
            self.assertTrue(any(e["title"]=="Test event" and e["kind"]=="provider" for e in result["records"]))
            self.assertFalse(result["forecasts_modified"])
        self.assertEqual(c.get("/api/v2/signals?limit=1000",auth=auth).status_code,422)

    def test_migrate_existing_ledger_with_approved_plan(self):
        source=self.root/"previous.sqlite3";old=Ledger(source,lambda:NOW)
        old.execute("initialize",{"budget":"100000"},"planner","import-source-0001")
        engine=BuyingEngine(old,CalendarReview(self.root/"datasets/india_market_calendar/v1"),self.root/"configs/manager_buying.json")
        plan=engine.generate("100000","monthly",0,"all","balanced","planner","import-generate-0001")
        engine.approve(plan["plan_id"],"planner","import-approve-0001")
        destination=self.root/"data/manager/ledger.sqlite3"
        expected=old.verify_journal()
        receipt=import_ledger(source,destination)
        self.assertEqual(receipt,expected)
        app,c,auth=self.start()
        self.assertEqual(c.get("/api/v2/verify",auth=auth).json(),expected)
        self.assertEqual(c.get("/api/v2/performance",auth=auth).status_code,200)
        with self.assertRaisesRegex(ValueError,"refusing"):import_ledger(source,destination)
