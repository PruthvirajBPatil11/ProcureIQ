from decimal import Decimal
from pathlib import Path
import unittest

from pydantic import ValidationError

from procure_iq.core.config import AppConfig, load_config

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "configs/default.yaml"


class ConfigTests(unittest.TestCase):
    def test_default_policy(self):
        config = load_config(DEFAULT)
        self.assertEqual(config.budget.amount, Decimal("1000000"))
        self.assertEqual(config.stop_loss_amount, Decimal("100000"))
        self.assertEqual(config.project.phase, 12)

    def test_stable_fingerprint(self):
        self.assertEqual(load_config(DEFAULT).fingerprint, load_config(DEFAULT).fingerprint)
        self.assertEqual(len(load_config(DEFAULT).fingerprint), 64)

    def test_profile_change_updates_target_and_hash(self):
        balanced = load_config(DEFAULT)
        conservative = load_config(DEFAULT, ROOT / "configs/risk_profiles/conservative.yaml")
        self.assertEqual(conservative.stop_loss_amount, Decimal("50000"))
        self.assertNotEqual(balanced.fingerprint, conservative.fingerprint)

    def test_invalid_budget_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["budget"]["amount"] = -1
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_invalid_currency_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["budget"]["currency"] = "usd"
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_invalid_loss_target_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["risk"]["stop_loss_pct_of_budget"] = 101
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_invalid_quantiles_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["forecast"]["quantiles"] = (0.5, 0.1)
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_unknown_keys_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["optimize"]["alhpa"] = 0.9
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_invalid_history_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["data"]["history_months"] = 1
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)

    def test_invalid_alpha_rejected(self):
        raw = load_config(DEFAULT).model_dump()
        raw["optimize"]["alpha"] = 1.0
        with self.assertRaises(ValidationError):
            AppConfig.model_validate(raw)
