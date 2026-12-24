from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import gzip
import json

from procure_iq.manager import history_binding as hb
from procure_iq.manager.commercial_history import FILES, digest


class ReplayHistoryBindingTests(TestCase):
    def test_exact_and_portable_and_changed_data(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            payload={n: "name,value\nabc,123\n" for n in FILES}
            for n, text in payload.items():
                if n.endswith(".gz"):
                    with gzip.open(root/n,"wb") as f:f.write(text.encode())
                else:(root/n).write_bytes(text.encode())
            m={"source_market_hash":"market","hotel_catalog_hash":"hotel",
               "schema_version":1,"sha256":{n:digest(root/n) for n in FILES}}
            (root/"manifest.json").write_text(json.dumps(m),encoding="utf-8")
            mm={"h1_file_sha256":dict(m["sha256"]),
                "h1_manifest_sha256":digest(root/"manifest.json"),
                "market_hash":"market","hotel_hash":"hotel","model_sha256":"model"}
            self.assertEqual(hb.verify_binding(root,m,mm)["mode"],"exact_archive_bytes")
            reference={n:hb.content_hash(root/n) for n in FILES}
            metadata=hb.json_hash({k:v for k,v in m.items() if k!="sha256"})
            with patch.multiple(hb,REFERENCE_MODEL_MANIFEST=hb.json_hash(mm),
                                REFERENCE_HISTORY_METADATA=metadata,
                                REFERENCE_CONTENT=reference):
                # Same CSV content, different newline, compressed bytes and JSON formatting.
                (root/"products.csv").write_bytes(payload["products.csv"].replace("\n","\r\n").encode())
                for n in ("checkpoints.csv.gz","outcomes.csv.gz"):
                    with gzip.GzipFile(root/n,"wb",compresslevel=1,mtime=0) as f:
                        f.write(payload[n].replace("\n","\r\n").encode())
                m["sha256"]={n:digest(root/n) for n in FILES}
                (root/"manifest.json").write_bytes(json.dumps(m,indent=2).replace("\n","\r\n").encode())
                self.assertEqual(hb.verify_binding(root,m,mm)["mode"],"verified_portable_content")
                wrong_model=dict(mm,model_sha256="different")
                with self.assertRaisesRegex(ValueError,"not the original"):
                    hb.verify_binding(root,m,wrong_model)
                altered_meta=dict(m,schema_version=2)
                with self.assertRaisesRegex(ValueError,"manifest metadata"):
                    hb.verify_binding(root,altered_meta,mm)
                (root/"products.csv").write_text("name,value\nabc,999\n")
                m["sha256"]["products.csv"]=digest(root/"products.csv")
                with self.assertRaisesRegex(ValueError,"products.csv"):
                    hb.verify_binding(root,m,mm)
                with self.assertRaisesRegex(ValueError,"catalog"):
                    hb.verify_binding(root,m,dict(mm,hotel_hash="wrong"))
