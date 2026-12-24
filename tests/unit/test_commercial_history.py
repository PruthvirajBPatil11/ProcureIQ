import csv
from collections import Counter
from datetime import date, datetime
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from procure_iq.manager.commercial_history import (
    generate, verify, export_events, digest, PROVENANCE, LEADS,
)

ROOT=Path(__file__).resolve().parents[2]


class CommercialHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.root=Path(cls.temp.name)
        cls.data=cls.root/"data"
        cls.manifest=generate(ROOT,cls.data,date(2026,1,1),date(2026,1,2))

    def test_verified_counts_and_all_markets(self):
        m=verify(self.data)
        self.assertEqual(m["products"],79)
        self.assertEqual(m["counts"]["outcomes"],158)
        self.assertEqual(m["counts"]["checkpoints"],158*len(LEADS))
        self.assertEqual(m["totals"]["booking_requests"],m["totals"]["bookings"]+m["totals"]["capacity_rejections"])
        self.assertEqual(m["totals"]["final_confirmed"],m["totals"]["bookings"]-m["totals"]["cancellations"])

    def test_reproducible_generation(self):
        other=self.root/"repeat"
        m=generate(ROOT,other,date(2026,1,1),date(2026,1,2))
        self.assertEqual(m,self.manifest)
        with self.assertRaises(FileExistsError):generate(ROOT,other,date(2026,1,1),date(2026,1,2))

    def test_tampered_file_and_rehashed_bad_rows_fail(self):
        import shutil
        copy=self.root/"tampered";shutil.copytree(self.data,copy)
        p=copy/"checkpoints.csv.gz"
        with p.open("ab") as f:f.write(b"tampered")
        with self.assertRaisesRegex(ValueError,"Hash mismatch"):verify(copy)
        with gzip.open(self.data/"checkpoints.csv.gz","rt",encoding="utf-8",newline="") as f:
            rows=list(csv.DictReader(f)); fields=list(rows[0])
        rows[0]["confirmed_units"]="999"
        with gzip.open(p,"wt",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
        manifest=json.loads((copy/"manifest.json").read_text())
        manifest["sha256"]["checkpoints.csv.gz"]=digest(p)
        (copy/"manifest.json").write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,"Inventory reconciliation"):verify(copy)

    def test_individual_events_reconcile_and_link(self):
        dest=self.root/"events.csv.gz"
        m=export_events(self.data,dest,date(2026,1,1),date(2026,1,2))
        self.assertEqual(m["counts"]["search"],self.manifest["totals"]["searches"])
        self.assertEqual(m["counts"]["booking"],self.manifest["totals"]["bookings"])
        self.assertEqual(m["counts"]["cancellation"],self.manifest["totals"]["cancellations"])
        self.assertEqual(m["sha256"],digest(dest))
        searches={};bookings={};active=set();ids=set();counts=Counter()
        group=None;previous=None
        with gzip.open(dest,"rt",encoding="utf-8",newline="") as f:
            for r in csv.DictReader(f):
                self.assertNotIn(r["event_id"],ids);ids.add(r["event_id"])
                self.assertEqual(r["provenance"],PROVENANCE)
                key=(r["product_id"],r["service_date"])
                ts=datetime.fromisoformat(r["synthetic_timestamp"])
                self.assertLess(ts.date(),date.fromisoformat(r["service_date"]))
                if key!=group:previous=None;group=key
                if previous:self.assertGreater(ts,previous)
                previous=ts
                sid,bid=r["search_id"],r["booking_id"]
                kind=r["event_type"];counts[kind]+=1
                if kind=="search":
                    self.assertNotIn(sid,searches);searches[sid]=r["search_outcome"]
                elif kind=="booking":
                    self.assertEqual(searches[sid],"confirmed")
                    self.assertNotIn(bid,bookings);bookings[bid]=sid;active.add(bid)
                else:
                    self.assertIn(bid,active);self.assertEqual(bookings[bid],sid);active.remove(bid)
        self.assertEqual(counts["search"]+counts["booking"]+counts["cancellation"],m["event_rows"])
        self.assertEqual(len(active),self.manifest["totals"]["final_confirmed"])
        with self.assertRaises(FileExistsError):export_events(self.data,dest)

    def test_invalid_ranges(self):
        with self.assertRaises(ValueError):generate(ROOT,self.root/"bad",date(2023,1,1),date(2024,1,1))
        with self.assertRaises(ValueError):export_events(self.data,self.root/"bad.csv.gz",date(2025,1,1),date(2026,1,1))
