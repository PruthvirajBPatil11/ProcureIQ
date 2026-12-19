from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import unittest

from procure_iq.api.main import app, health
from procure_iq.core.cli import main

ROOT = Path(__file__).resolve().parents[2]


class BootstrapTests(unittest.TestCase):
    def test_cli_valid_config(self):
        with redirect_stdout(io.StringIO()) as output:
            status = main(["validate-config", "--config", str(ROOT / "configs/default.yaml")])
        self.assertEqual(status, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["status"], "valid")
        self.assertEqual(payload["stop_loss_target"], "100000")

    def test_cli_rejects_missing_file(self):
        with redirect_stderr(io.StringIO()):
            status = main(["validate-config", "--config", "no-such-file.yaml"])
        self.assertEqual(status, 2)

    def test_health_does_not_claim_readiness(self):
        self.assertTrue(any(route.path == "/health" for route in app.routes))
        self.assertEqual(health().status, "ok")
        self.assertFalse(health().planner_available)

    def test_mapping_covers_canonical_fields(self):
        import yaml
        path = ROOT / "configs/tbo_schema_map.yaml"
        mapping = yaml.safe_load(path.read_text())
        required = {
            "product_id", "product_type", "city", "supplier", "stay_date", "booking_ts",
            "lead_days", "units", "price", "cancelled", "sold_out_flag", "channel", "agent_id",
        }
        self.assertEqual(set(mapping["canonical_to_proposed_tbo"]), required)
        self.assertEqual(mapping["status"], "unverified_proposed_mapping")
