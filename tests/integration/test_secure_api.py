"""Secured pilot tests; all keys generated in disposable directories."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from fastapi.testclient import TestClient

from procure_iq.api.access import Access, init_access
from procure_iq.api.main import create_app
from procure_iq.api.operations import Limiter, route_label, MAX_BODY

ROOT = Path(__file__).resolve().parents[2]


class SecuredAPITests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        shutil.copytree(ROOT/"configs", self.root/"configs")
        self.private = self.root/".private"
        receipt = init_access(self.private)
        self.keys = json.loads((self.private/"credentials.json").read_text())
        self.assertNotIn(self.keys["planner"], json.dumps(receipt))
        self.assertNotIn(self.keys["viewer"], (self.private/"access.json").read_text())
        self.app = create_app(self.root,test_mode=True,auth_mode="required",
                              access_path=self.private/"access.json")
        self.client = TestClient(self.app)
        self.viewer = ("viewer",self.keys["viewer"])
        self.planner = ("planner",self.keys["planner"])

    def test_public_liveness_not_readiness(self):
        self.assertEqual(self.client.get("/health").status_code,200)
        result = self.client.get("/ready")
        self.assertEqual(result.status_code,503)
        self.assertEqual(result.json(),{"status":"not_ready","execution_authorized":False})

    def test_missing_and_invalid_credentials_challenge(self):
        for auth in (None,("planner","wrong"),("viewer",self.keys["planner"])):
            result = self.client.get("/api/v1/status",auth=auth)
            self.assertEqual(result.status_code,401)
            self.assertIn("Basic",result.headers["www-authenticate"])
            self.assertIn("x-request-id",result.headers)
            self.assertIn("frame-ancestors",result.headers["content-security-policy"])

    def test_viewer_read_only_and_planner_role(self):
        result = self.client.get("/api/v1/status",auth=self.viewer)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["role"],"viewer")
        self.assertFalse(result.json()["can_generate"])
        self.assertEqual(self.client.post("/api/v1/plans",json={},auth=self.viewer).status_code,403)
        self.assertEqual(self.client.get("/metrics",auth=self.viewer).status_code,403)
        self.assertTrue(self.client.get("/api/v1/status",auth=self.planner).json()["can_generate"])
        self.assertEqual(self.client.post("/api/v1/plans",json={},auth=self.planner).status_code,422)

    def test_protected_assets_and_openapi_no_cdn_docs(self):
        self.assertEqual(self.client.get("/").status_code,401)
        self.assertEqual(self.client.get("/assets/app.js").status_code,401)
        self.assertEqual(self.client.get("/",auth=self.viewer).status_code,200)
        self.assertEqual(self.client.get("/assets/app.js",auth=self.viewer).status_code,200)
        self.assertEqual(self.client.get("/openapi.json",auth=self.viewer).status_code,200)
        self.assertEqual(self.client.get("/docs",auth=self.planner).status_code,404)

    def test_body_bytes_and_origin_checked(self):
        url="/api/v1/plans"
        self.assertEqual(self.client.post(url,json={},auth=self.planner,
            headers={"Origin":"https://elsewhere.test"}).status_code,403)
        self.assertEqual(self.client.post(url,content=b"x"*(MAX_BODY+1),auth=self.planner,
            headers={"Content-Type":"application/json","Content-Length":"1"}).status_code,413)
        self.assertEqual(self.client.post(url,content=b"{}",auth=self.planner,
            headers={"Content-Type":"application/json","Content-Length":"1"}).status_code,400)
        self.assertEqual(self.client.post(url,json={},auth=self.planner,
            headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)

    def test_plan_window_bounds_and_retry_after(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/api/v1/plans",json={},auth=self.planner).status_code,422)
        r=self.client.post("/api/v1/plans",json={},auth=self.planner)
        self.assertEqual(r.status_code,429)
        self.assertEqual(r.headers["retry-after"],"60")

    def test_failure_window_does_not_block_valid_role(self):
        for _ in range(20):
            self.assertEqual(self.client.get("/",auth=("planner","bad")).status_code,401)
        self.assertEqual(self.client.get("/").status_code,429)
        self.assertEqual(self.client.get("/",auth=self.viewer).status_code,200)

    def test_audit_redaction_and_metrics(self):
        with self.assertLogs("procure_iq.audit",level="INFO") as captured:
            r=self.client.get("/api/v1/status?probe=secret-query",auth=self.planner,
                              headers={"X-Request-ID":"unsafe-user-id"})
        event=json.loads(captured.records[-1].getMessage())
        self.assertEqual(event["request_id"],r.headers["x-request-id"])
        self.assertEqual(event["role"],"planner")
        self.assertEqual(event["route"],"/api/v1/status")
        text=json.dumps(event)
        for forbidden in ("secret-query","unsafe-user-id",self.keys["planner"]):
            self.assertNotIn(forbidden,text)
        metrics=self.client.get("/metrics",auth=self.planner)
        self.assertEqual(metrics.status_code,200)
        self.assertIn('procureiq_http_requests_total{route="/api/v1/status",status_class="2xx"} 1',metrics.text)
        self.assertNotIn(self.keys["planner"],metrics.text)

    def test_fail_closed_and_no_credential_overwrite(self):
        with self.assertRaisesRegex(ValueError,"missing or invalid"):
            create_app(self.root,test_mode=True,auth_mode="required",access_path=self.root/"missing")
        with self.assertRaises(ValueError):
            Access("invalid")
        with self.assertRaises(FileExistsError):
            init_access(self.private)

    def test_local_mode_remote_client_blocked(self):
        local = create_app(self.root,test_mode=True)
        with TestClient(local,client=("192.0.2.10",12345)) as remote:
            self.assertEqual(remote.get("/").status_code,403)
        with TestClient(local,client=("127.0.0.1",12345)) as loopback:
            self.assertEqual(loopback.get("/").status_code,200)

    def test_limiter_clock_and_route_cardinality(self):
        t=[0]
        limiter=Limiter(2,clock=lambda:t[0])
        self.assertTrue(limiter.allow()); self.assertTrue(limiter.allow())
        self.assertFalse(limiter.allow())
        t[0]=60
        self.assertTrue(limiter.allow())
        self.assertEqual(route_label("/unknown-secret-item"),"other")
        self.assertEqual(route_label("/api/v1/plans/sensitive-identifier"),"/api/v1/plans/{run_id}")
