"""Local API safety, bounded request contracts, and missing-data behavior."""
from pathlib import Path
import shutil
import tempfile
import unittest

from fastapi.testclient import TestClient

from procure_iq.api.main import create_app

ROOT = Path(__file__).resolve().parents[2]


class DashboardAPITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(ROOT/"configs", root/"configs")
        self.app = create_app(root, test_mode=True)
        self.client = TestClient(self.app)
        self.body = {"budget":"5000","as_of":"2026-09-20","risk_profile":"balanced"}

    def test_static_dashboard_and_versioned_schema(self):
        result = self.client.get("/")
        self.assertEqual(result.status_code,200)
        self.assertIn("Portfolio planner",result.text)
        self.assertIn("/assets/app.js",result.text)
        self.assertEqual(self.client.get("/assets/app.js").status_code,200)
        self.assertEqual(self.client.get("/assets/styles.css").status_code,200)
        self.assertIn("/api/v1/plans",self.client.get("/openapi.json").json()["paths"])
        self.assertIn("frame-ancestors 'none'",result.headers["content-security-policy"])
        self.assertEqual(result.headers["cache-control"],"no-store")

    def test_missing_artifacts_fail_closed(self):
        health = self.client.get("/health").json()
        self.assertEqual(health["phase"],11)
        self.assertFalse(health["planner_available"])
        status = self.client.get("/api/v1/status").json()
        self.assertFalse(status["planner_available"])
        self.assertFalse(status["ranking"]["available"])
        self.assertFalse(status["execution_authorized"])
        self.assertEqual(self.client.get("/api/v1/opportunities",params={"as_of":"2026-09-20"}).status_code,404)
        self.assertEqual(self.client.get("/api/v1/plans/default").status_code,404)
        self.assertEqual(self.client.post("/api/v1/plans",json=self.body).status_code,404)

    def test_invalid_budget_rejected(self):
        for value in ("0","-1","10000001","0.001","NaN","Infinity"):
            with self.subTest(value=value):
                self.assertEqual(self.client.post("/api/v1/plans",json=self.body|{"budget":value}).status_code,422)

    def test_invalid_policy_and_arbitrary_path_rejected(self):
        self.assertEqual(self.client.post("/api/v1/plans",json=self.body|{"risk_profile":"../../default"}).status_code,422)
        self.assertEqual(self.client.post("/api/v1/plans",json=self.body|{"out":"/etc/passwd"}).status_code,422)
        self.assertEqual(self.client.get("/api/v1/plans/not-a-run").status_code,404)
        self.assertEqual(self.client.get("/api/v1/replays/unrecognized").status_code,422)

    def test_cross_origin_host_and_media_type_rejected(self):
        self.assertEqual(self.client.post("/api/v1/plans",json=self.body,headers={"Origin":"https://outside.invalid"}).status_code,403)
        self.assertEqual(self.client.get("/health",headers={"Host":"outside.invalid"}).status_code,400)
        self.assertEqual(self.client.post("/api/v1/plans",data=self.body).status_code,415)
        self.assertEqual(self.client.post("/api/v1/plans",json=self.body|{"extra":"x"*5000}).status_code,413)

    def test_pagination_validation(self):
        for args in ({"limit":101},{"limit":0},{"offset":-1},{"product_type":"car"}):
            self.assertEqual(self.client.get("/api/v1/opportunities",params={"as_of":"2026-09-20"}|args).status_code,422)

    def test_concurrent_generation_rejected(self):
        lock = self.app.state.artifacts._plan_lock
        lock.acquire()
        try:
            self.assertEqual(self.client.post("/api/v1/plans",json=self.body).status_code,429)
        finally:
            lock.release()

    def test_live_feed_read_without_historical_artifacts(self):
        from datetime import datetime, timezone
        from procure_iq.agents.live_feed.contracts import Signal, IST
        from procure_iq.agents.live_feed.store import append_batch, DB_RELATIVE

        result=self.client.get("/api/v1/live-events",params={"city":"Bengaluru"})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()["status"],"not_initialized")
        root=self.app.state.artifacts.root
        now=datetime.now(timezone.utc)
        item=Signal(provider="predicthq",source_id="fixture1",city="Bengaluru",
                    title="MOCK fixture",category="conferences",starts=now.astimezone(IST).date(),ends=now.astimezone(IST).date(),
                    priority="monitor",reason="test fixture only",
                    source_reference="https://docs.predicthq.com/api/events/search-events")
        append_batch(root/DB_RELATIVE,"predicthq","Bengaluru",now,"ok",[item])
        data=self.client.get("/api/v1/live-events",params={"city":"Bengaluru","provider":"predicthq"}).json()
        self.assertEqual(data["total"],1)
        self.assertFalse(data["forecasts_modified"])
        self.assertFalse(data["execution_authorized"])
        self.assertFalse(self.client.get("/api/v1/status").json()["planner_available"])
        self.assertEqual(self.client.get("/api/v1/live-events",params={"city":"invalid"}).status_code,404)
