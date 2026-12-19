from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from procure_iq.core.config import load_config
from procure_iq.data.adapters.market_file import market_sources
from procure_iq.data.simulator.settings import SimulatorSettings, load_simulator_settings
from procure_iq.data.simulator.storage import generate_world, verify_world
from procure_iq.data.simulator.stream import replay_stream

ROOT = Path(__file__).resolve().parents[2]


class WorldPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.config = load_config(ROOT / "configs/default.yaml")
        settings = load_simulator_settings(ROOT / "configs/simulator.yaml")
        cls.settings = SimulatorSettings.model_validate(settings.model_dump() | {
            "cities": ("Bengaluru", "Delhi"), "routes": (("Bengaluru", "Delhi"),),
        })
        cls.data = cls.root / "world"
        cls.manifest = generate_world(cls.config, cls.settings, cls.data, limit_days=2)

    def test_manifest_integrity(self):
        report = verify_world(self.data)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["files"], 6)
        counts = self.manifest["quality"]["counts"]
        self.assertEqual(counts["market_observations"], self.manifest["catalog_products"] * 2 * 6)
        self.assertEqual(counts["booked_units"] - counts["cancelled_units"],
                         counts["final_confirmed_units"])

    def test_same_config_same_dataset(self):
        another = generate_world(self.config, self.settings, self.root / "repeat", limit_days=2)
        self.assertEqual(self.manifest["dataset_id"], another["dataset_id"])
        self.assertEqual(self.manifest["files"], another["files"])

    def test_never_overwrite_existing_world(self):
        with self.assertRaises(FileExistsError):
            generate_world(self.config, self.settings, self.data, limit_days=1)

    def test_corruption_detected(self):
        path = self.root / "tampered"
        generate_world(self.config, self.settings, path, limit_days=1)
        with (path / "catalog.csv.gz").open("ab") as stream:
            stream.write(b"tampered")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            verify_world(path)

    def test_replay_chronological_and_observable_only(self):
        rows = list(replay_stream(self.data, limit=100))
        self.assertGreater(len(rows), 0)
        times = [datetime.fromisoformat(row["timestamp"]) for row in rows]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all("requested_units" not in row["record"] for row in rows))
        self.assertTrue(all("rejected_units" not in row["record"] for row in rows))

    def test_adapter_registry_reads_only_market_observations(self):
        src = market_sources(self.data).create(self.config.data.source)
        row = next(src.records(self.config))
        self.assertNotIn("requested_units", row)
        self.assertEqual(row["provenance"], "synthetic")
