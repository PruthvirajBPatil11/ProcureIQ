from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from procure_iq.agents.live_feed.contracts import load_settings
from procure_iq.agents.live_feed.ingest import poll
from procure_iq.agents.live_feed.http import ProviderError
from procure_iq.agents.live_feed.store import latest, verify_history
ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,12,20,9,tzinfo=timezone.utc)

class EventWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"events.sqlite3"
        self.settings=load_settings(ROOT/"configs/live_events.yaml")
    def test_all_markets_event_only(self):
        request=Mock(return_value={"results":[],"next":None,"count":0})
        result=poll(self.db,self.settings,list(self.settings.cities),environ={"PREDICTHQ_TOKEN":"fixture"},clock=lambda:NOW,request=request)
        self.assertEqual(len(result),15)
        self.assertTrue(all(x["provider"]=="predicthq" and x["status"]=="ok" for x in result))
        self.assertEqual(request.call_count,15)
        self.assertEqual(verify_history(self.db)["batches"],15)
    def test_missing_token_and_provider_failure_defer(self):
        request=Mock(side_effect=ProviderError("provider HTTP 429; retry later"))
        result=poll(self.db,self.settings,["Goa","Delhi"],environ={},clock=lambda:NOW,request=request)
        self.assertEqual([r["status"] for r in result],["skipped","skipped"])
        request.assert_not_called()
        result=poll(self.db,self.settings,["Goa","Delhi"],environ={"PREDICTHQ_TOKEN":"fixture"},clock=lambda:NOW,request=request)
        self.assertEqual([r["status"] for r in result],["failed","skipped"])
        request.assert_called_once()
        self.assertEqual(latest(self.db,self.settings,now=NOW,provider="predicthq").status,"no_successful_snapshot")
