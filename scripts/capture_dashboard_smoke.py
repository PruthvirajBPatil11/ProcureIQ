"""Capture actual API results for the optional Node DOM-logic smoke harness.

This requires the normal Phase 5 ranking, Phase 7 default playbook, and Phase 8
stress replay. The temporary generated plan is deleted only after this test.
"""
import argparse
import json
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from procure_iq.api.main import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("data/processed/dashboard/smoke-fixture.json"))
    parser.add_argument("--event-cutoff", default="2026-09-29")
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError("choose a new fixture output path")
    root = Path.cwd()
    work = root/"data/processed/dashboard"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".smoke-", dir=work) as temp:
        app = create_app(root, test_mode=True)
        app.state.artifacts.runs = Path(temp)
        client = TestClient(app)

        def get(url, **kwargs):
            response = client.get(url, **kwargs)
            response.raise_for_status()
            return response.json()

        status = get("/api/v1/status")
        assert status["planner_available"]
        plan = get("/api/v1/plans/default")
        opportunities = get("/api/v1/opportunities", params={
            "as_of": status["ranking"]["cutoffs"][0], "limit":12})
        forecast = get("/api/v1/forecasts", params={"row_id":opportunities["rows"][0]["row_id"]})
        response = client.post("/api/v1/plans", json={"budget":"5000","risk_profile":"balanced",
                                                    "as_of":status["ranking"]["cutoffs"][0]})
        response.raise_for_status()
        generated = response.json()
        replay = get("/api/v1/replays/stress")
        value = dict(status=status, plan=plan, opportunities=opportunities, forecast=forecast,
                     generated=generated, replay=replay)
        value["explanation"] = get("/api/v1/explanations/opportunity", params={"row_id":forecast["selected"]["row_id"]})
        if status.get("event_scout_present"):
            value["events"] = get("/api/v1/events", params={"as_of":args.event_cutoff})
        if status.get("live_feed_present"):
            value["live"] = get("/api/v1/live-events", params={"city":"Bengaluru", "limit":25})
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as handle:
            json.dump(value, handle, allow_nan=False)
    print("Captured actual API payloads:", args.out)


if __name__ == "__main__":
    main()
