from datetime import datetime
from pathlib import Path
import shutil
import tempfile
import unittest

from procure_iq.core.config import load_config
from procure_iq.data.simulator.settings import SimulatorSettings, load_simulator_settings
from procure_iq.data.simulator.storage import generate_world
from procure_iq.features.settings import FeatureSettings, load_feature_settings
from procure_iq.features.storage import build_features, verify_features
from procure_iq.simulate.market import read_rows

ROOT = Path(__file__).resolve().parents[2]


class FeaturePipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.config = load_config(ROOT/"configs/default.yaml")
        raw = load_simulator_settings(ROOT/"configs/simulator.yaml").model_dump()
        cls.simulator = SimulatorSettings.model_validate(raw | {
            "cities": ("Bengaluru","Delhi"), "routes": (("Bengaluru","Delhi"),),
        })
        cls.dataset = cls.root/"world"
        generate_world(cls.config,cls.simulator,cls.dataset,limit_days=20)
        raw = load_feature_settings(ROOT/"configs/features.yaml").model_dump()
        cls.settings = FeatureSettings.model_validate(raw | {"validation_days": 5,"test_days": 5})
        cls.output = cls.root/"features"
        cls.manifest = build_features(cls.dataset,cls.output,cls.config,cls.settings)

    def test_coverage_and_alignment(self):
        self.assertEqual(self.manifest["rows"],15*20*5)
        features = list(read_rows(self.output/"features.csv.gz"))
        labels = list(read_rows(self.output/"labels.csv.gz"))
        self.assertEqual(len(features),len(labels))
        self.assertEqual(len({r["row_id"] for r in features}),len(features))
        self.assertEqual([f["row_id"] for f in features],[y["row_id"] for y in labels])
        self.assertTrue(all(r["lead_days"]!="0" for r in features))
        self.assertNotIn("remaining_net_confirmed",features[0])
        self.assertNotIn("requested_units",features[0])

    def test_purged_split_never_leaks(self):
        bounds = self.manifest["split_boundaries"]
        v = datetime.fromisoformat(bounds["validation_start"])
        t = datetime.fromisoformat(bounds["test_start"])
        for y in read_rows(self.output/"labels.csv.gz"):
            cutoff = datetime.fromisoformat(y["observed_at"])
            label_time = datetime.fromisoformat(y["label_available_at"])
            self.assertLess(cutoff,label_time)
            if y["split"]=="train":
                self.assertLess(label_time,v)
            elif y["split"]=="validation":
                self.assertGreaterEqual(cutoff,v)
                self.assertLess(label_time,t)
            elif y["split"]=="test":
                self.assertGreaterEqual(cutoff,t)
        self.assertGreater(self.manifest["counts_by_split"]["purged"],0)

    def test_verify_and_tamper(self):
        self.assertEqual(verify_features(self.output)["files"],2)
        self.assertTrue(verify_features(self.output, deep=True)["deep_verified"])
        tampered = self.root/"tampered"
        shutil.copytree(self.output,tampered)
        with (tampered/"labels.csv.gz").open("ab") as handle:
            handle.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"integrity mismatch"):
            verify_features(tampered)

    def test_repeated_small_dataset_is_byte_identical(self):
        other = build_features(self.dataset,self.root/"again",self.config,self.settings)
        self.assertEqual(self.manifest["feature_set_id"],other["feature_set_id"])
        self.assertEqual(self.manifest["files"],other["files"])

    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):
            build_features(self.dataset,self.output,self.config,self.settings)

    def test_preview_only_does_not_claim_training_ready(self):
        preview = build_features(self.dataset,self.root/"preview",self.config,self.settings,limit_days=2)
        self.assertTrue(preview["preview_only"])
        self.assertEqual(preview["rows"],15*2*5)
        self.assertEqual(preview["market_product_service_groups"],15*20)
