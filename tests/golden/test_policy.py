from decimal import Decimal
from pathlib import Path
import unittest

from procure_iq.core.config import load_config

ROOT = Path(__file__).resolve().parents[2]


class GoldenPolicyTests(unittest.TestCase):
    def test_all_profiles(self):
        for profile, target in [
            ("conservative", "50000"), ("balanced", "100000"), ("aggressive", "200000")
        ]:
            with self.subTest(profile=profile):
                config = load_config(
                    ROOT / "configs/default.yaml",
                    ROOT / f"configs/risk_profiles/{profile}.yaml",
                )
                self.assertEqual(config.stop_loss_amount, Decimal(target))
