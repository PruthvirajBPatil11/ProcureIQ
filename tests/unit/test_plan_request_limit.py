"""Local unlimited plan generation retains other HTTP safety checks."""
import unittest
from unittest.mock import patch

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from procure_iq.api.operations import OperationsMiddleware, Telemetry


class AccessStub:
    mode = "required"

    def authenticate(self, authorization):
        return {"planner": "planner", "viewer": "viewer"}.get(authorization)


async def generate(request):
    return JSONResponse({"received": await request.json()}, status_code=201)


class PlanLimitTests(unittest.TestCase):
    def start(self, limit):
        app = Starlette(routes=[Route("/api/v2/buying/plans", generate, methods=["POST"])])
        app.add_middleware(OperationsMiddleware, access=AccessStub(), telemetry=Telemetry())
        env = {"PROCURE_IQ_PLAN_LIMIT": str(limit)}
        return patch.dict("os.environ", env), TestClient(app)

    def test_unlimited_and_other_controls(self):
        env, client = self.start(0)
        with env, client:
            for i in range(25):
                response = client.post("/api/v2/buying/plans", json={"i": i}, headers={"Authorization": "planner"})
                self.assertEqual(response.status_code, 201)
            self.assertEqual(client.post("/api/v2/buying/plans", json={}, headers={"Authorization": "viewer"}).status_code, 403)
            self.assertEqual(client.post("/api/v2/buying/plans", json={}, headers={"Authorization": "planner", "Origin": "https://other.example"}).status_code, 403)
            for _ in range(20):
                self.assertEqual(client.post("/api/v2/buying/plans", json={}).status_code, 401)
            self.assertEqual(client.post("/api/v2/buying/plans", json={}).status_code, 429)

    def test_positive_limit_can_be_restored(self):
        env, client = self.start(2)
        with env, client:
            for _ in range(2):
                self.assertEqual(client.post("/api/v2/buying/plans", json={}, headers={"Authorization": "planner"}).status_code, 201)
            response = client.post("/api/v2/buying/plans", json={}, headers={"Authorization": "planner"})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["Retry-After"], "60")


if __name__ == "__main__":
    unittest.main()
