import json
import tempfile
from pathlib import Path
import unittest

import numpy as np

from procure_iq.data.simulator.storage import json_digest
from procure_iq.explain.artifact import ExplainedRow, validate_row, verify_payload, publish, calculate
from procure_iq.explain.shapley import GROUPS, TARGETS, METHOD, check_groups, shapley_values


class ShapleyTests(unittest.TestCase):
    def test_complete_partition(self):
        check_groups()
        self.assertEqual(len(GROUPS), 8)

    def test_linear_exact_and_dummy(self):
        values = np.array([[5+2*(m&1!=0)-3*(m&2!=0)] for m in range(8)])
        np.testing.assert_allclose(shapley_values(values,3).ravel(),[2,-3,0])

    def test_symmetric_interaction_shared_equally(self):
        values = np.array([[0],[0],[0],[10]])
        np.testing.assert_allclose(shapley_values(values,2).ravel(),[5,5])

    def test_nonfinite_and_wrong_shape(self):
        for values in (np.array([1,2,3]),np.array([[0],[np.nan]]),np.zeros((3,1))):
            with self.assertRaises(ValueError):
                shapley_values(values,1)

    def test_requires_explicit_model_trust(self):
        with self.assertRaisesRegex(ValueError,"trust-local"):
            calculate(Path("missing"),Path("missing"),Path("missing"))


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"explanations.json"
        self.ranked = {"row_id":"selected",**dict.fromkeys(TARGETS,2)}
        self.manifest = {key:"a"*64 for key in ("ranking_id","forecast_id","feature_set_id")}
        values = dict.fromkeys(GROUPS,0)
        values["market_identity"]=1
        self.entry = {"row_id":"selected","reference_ids":["a","b","c","d"],
                      "outputs":{k:{"baseline":1,"prediction":2,"contributions":dict(values)} for k in TARGETS}}
        self.doc = {"schema_version":1,"method":METHOD,"provenance":"synthetic_not_tbo",
                    **self.manifest,"groups":{k:list(v) for k,v in GROUPS.items()},
                    "rows":[self.entry],"execution_authorized":False}

    def write(self):
        publish(self.path,self.doc|{"explanation_id":json_digest(self.doc)},replace=True)

    def verify(self):
        return verify_payload(self.path,self.manifest,{"selected":self.ranked})

    def test_valid_artifact_and_no_overwrite(self):
        self.write()
        _, rows=self.verify()
        self.assertEqual(set(rows),{"selected"})
        with self.assertRaises(FileExistsError):
            publish(self.path,self.doc)

    def test_rehashed_nonadditive_or_wrong_prediction_rejected(self):
        self.entry["outputs"]["demand_p50"]["contributions"]["market_identity"]=3
        self.write()
        with self.assertRaisesRegex(ValueError,"additivity"):
            self.verify()
        self.entry["outputs"]["demand_p50"]["prediction"]=4
        self.write()
        with self.assertRaisesRegex(ValueError,"prediction differs"):
            self.verify()

    def test_rehashed_wrong_lineage_rejected(self):
        self.doc["forecast_id"]="b"*64
        self.write()
        with self.assertRaisesRegex(ValueError,"lineage"):
            self.verify()

    def test_invalid_reference_duplicates(self):
        self.entry["reference_ids"]=["a","a","b","c"]
        row=ExplainedRow.model_validate(self.entry)
        with self.assertRaisesRegex(ValueError,"reference"):
            validate_row(row,self.ranked)
