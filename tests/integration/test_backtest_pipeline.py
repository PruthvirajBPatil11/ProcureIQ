from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal
import csv
import json
import shutil
import unittest

from procure_iq.core.config import load_config
from procure_iq.data.simulator.settings import load_simulator_settings, SimulatorSettings
from procure_iq.data.simulator.storage import generate_world
from procure_iq.pipelines.backtest import run_backtest, verify_backtest
from procure_iq.simulate.market import prepare_market
from procure_iq.simulate.settings import load_backtest_settings, BacktestSettings

ROOT = Path(__file__).resolve().parents[2]


class BacktestPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.config = load_config(ROOT / "configs/default.yaml")
        raw = load_simulator_settings(ROOT / "configs/simulator.yaml").model_dump()
        raw.update(cities=("Bengaluru", "Delhi"), routes=(("Bengaluru", "Delhi"),))
        cls.simulator = SimulatorSettings.model_validate(raw)
        cls.dataset = cls.root / "world"
        generate_world(cls.config, cls.simulator, cls.dataset, limit_days=20)
        raw = load_backtest_settings(ROOT / "configs/backtest.yaml").model_dump()
        cls.settings = BacktestSettings.model_validate(raw | {
            "comparison_lag_days": 15, "evaluation_days": 3,
        })
        cls.out = cls.root / "run"
        cls.result = run_backtest(cls.dataset, cls.out, cls.config, cls.settings)

    def test_identical_candidate_universe_and_commission(self):
        self.assertEqual(self.result["candidate_count"], 45)
        rows = self.result["metrics"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(set(row["baseline_commission"] for row in rows)), 1)
        self.assertFalse(self.result["stop_loss_enforced"])

    def test_cutoff_safe_candidates(self):
        market = prepare_market(self.dataset, self.config, self.settings)
        for rows in market.candidates_by_day.values():
            for c in rows:
                self.assertLess(c.history_available_at, c.decision_at)
                self.assertNotIn("oracle", str(c))
                self.assertFalse(hasattr(c, "final_confirmed"))

    def test_evidence_and_reference_labeled(self):
        manifest = json.loads((self.out / "backtest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["run_id"], self.result["run_id"])
        oracle = next(m for m in manifest["metrics"] if m["policy"] == "oracle_reference")
        self.assertTrue(oracle["is_hindsight_reference"])
        with (self.out / "trades.csv").open(encoding="utf-8", newline="") as handle:
            for trade in csv.DictReader(handle):
                self.assertLessEqual(int(trade["bought_units"]), int(trade["max_units"]))
                self.assertGreaterEqual(int(trade["bought_units"]), int(trade["min_lot"]))

    def test_same_data_same_result_and_output_hashes(self):
        second = run_backtest(self.dataset, self.root / "repeat", self.config, self.settings)
        self.assertEqual(second["run_id"], self.result["run_id"])
        self.assertEqual(second["files"], self.result["files"])

    def test_missing_history_rejected(self):
        settings = BacktestSettings.model_validate(self.settings.model_dump() | {
            "evaluation_days": 20,
        })
        with self.assertRaisesRegex(ValueError, "insufficient"):
            prepare_market(self.dataset, self.config, settings)

    def test_output_not_overwritten(self):
        with self.assertRaises(FileExistsError):
            run_backtest(self.dataset, self.out, self.config, self.settings)

    def test_portfolio_budget_and_pnl_reconciliation(self):
        with (self.out / "daily.csv").open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                self.assertLessEqual(Decimal(row["deployed_capital"]), self.config.budget.amount)
        for row in self.result["metrics"]:
            self.assertEqual(
                Decimal(row["baseline_commission"]) + Decimal(row["incremental_profit"]),
                Decimal(row["total_contribution"]),
            )

    def test_backtest_report_integrity(self):
        result = verify_backtest(self.out)
        self.assertEqual(result["files"], 3)
        self.assertEqual(result["run_id"], self.result["run_id"])
        altered = self.root / "altered"
        shutil.copytree(self.out, altered)
        with (altered / "daily.csv").open("a", encoding="utf-8") as handle:
            handle.write("tampered")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            verify_backtest(altered)
