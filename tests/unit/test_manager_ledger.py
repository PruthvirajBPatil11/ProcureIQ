import sqlite3
from contextlib import closing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path

from procure_iq.manager.ledger import Ledger, LedgerError, money


class ManagerLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"ledger.sqlite3"
        self.now=datetime(2026,12,20,10,tzinfo=timezone.utc)
        self.ledger=Ledger(self.path,clock=lambda:self.now)
        self.n=0

    def run_action(self,action,payload,key=None):
        self.n+=1
        return self.ledger.execute(action,payload,"planner",key or f"request-key-{self.n:08}")

    def open(self,budget="100000.00"):
        return self.run_action("initialize",{"budget":budget})

    def purchase(self,**overrides):
        return self.run_action("purchase",self.payload(**overrides))

    def payload(self,**overrides):
        return {"reference":"PO-001","product_type":"hotel","city":"Goa","origin":None,
                "supplier":"Demo supplier","product":"Hotel A · room only",
                "service_date":"2026-12-31","units":10,"unit_cost":"2000.00","ask":"3000.00"}|overrides

    def test_exact_money_and_initial_state(self):
        self.assertEqual(money("123.45"),12345)
        for invalid in ["NaN","Infinity","1.001","-1","1e3","01","0",1.25]:
            with self.subTest(invalid=invalid),self.assertRaises(LedgerError):
                money(invalid)
        self.assertFalse(self.ledger.summary()["initialized"])
        self.open()
        self.assertEqual(self.ledger.summary()["available_cash_paise"],10_000_000)

    def test_budget_recycles_only_on_settlement(self):
        self.open();lot=self.purchase()["lot_id"]
        s=self.ledger.summary()
        self.assertEqual(s["available_cash_paise"],8_000_000)
        self.assertEqual(s["outstanding_cost_paise"],2_000_000)
        self.run_action("price_adjustment",{"lot_id":lot,"version":1,"ask":"3200","reason":"Review asking price"})
        self.assertEqual(self.ledger.summary()["available_cash_paise"],8_000_000)
        receipt=self.run_action("settle_sale",{"lot_id":lot,"version":2,"units":3,"unit_revenue":"3000","fees":"100","reason":"Settled transfer"})
        self.assertEqual(receipt["cash_delta_paise"],890_000)
        self.assertEqual(receipt["realized_delta_paise"],290_000)
        s=self.ledger.summary()
        self.assertEqual(s["available_cash_paise"],8_890_000)
        self.assertEqual(s["outstanding_cost_paise"],1_400_000)
        self.assertEqual(s["realized_net_paise"],290_000)
        self.assertEqual(s["available_cash_paise"]+s["outstanding_cost_paise"],s["opening_budget_paise"]+s["realized_net_paise"])
        self.assertEqual(s["by_type"]["hotel"]["unsold_units"],7)
        self.assertEqual(self.ledger.verify_journal()["realized_net_paise"],290_000)

    def test_expiry_no_cash_and_realized_loss(self):
        self.open();lot=self.purchase()["lot_id"]
        with self.assertRaisesRegex(LedgerError,"after the travel date"):
            self.run_action("expire",{"lot_id":lot,"version":1,"reason":"Too early"})
        self.now+=timedelta(days=13)
        self.run_action("expire",{"lot_id":lot,"version":1,"reason":"Unsold after checkout date"})
        s=self.ledger.summary()
        self.assertEqual(s["available_cash_paise"],8_000_000)
        self.assertEqual(s["realized_net_paise"],-2_000_000)
        self.assertEqual(s["outstanding_cost_paise"],0)
        self.assertEqual(s["by_type"]["hotel"]["expired_units"],10)

    def test_retry_idempotent_and_conflicting_payload(self):
        self.open();key="idempotent-purchase-key"
        a=self.run_action("purchase",self.payload(),key)
        b=self.run_action("purchase",self.payload(),key)
        self.assertEqual(a["lot_id"],b["lot_id"])
        self.assertTrue(b["replayed"])
        with self.assertRaisesRegex(LedgerError,"different operation"):
            self.run_action("purchase",self.payload(units=11),key)
        self.assertEqual(self.ledger.audit()["total"],2)

    def test_duplicate_reference_and_overspend(self):
        self.open("20000")
        self.purchase()
        with self.assertRaises(LedgerError):
            self.purchase(reference="PO-002")
        self.assertEqual(self.ledger.inventory()["total"],1)
        self.assertEqual(self.ledger.summary()["available_cash_paise"],0)
        # Recycled revenue funds a later buy; duplicate reference still refused.
        row=self.ledger.inventory()["records"][0]
        self.run_action("settle_sale",{"lot_id":row["id"],"version":1,"units":10,"unit_revenue":"3000","fees":"0","reason":"Settled"})
        with self.assertRaisesRegex(LedgerError,"already recorded"):
            self.purchase(reference="po-001")
        self.purchase(reference="PO-002",units=5)

    def test_stale_version_oversettle_and_fees_rejected(self):
        self.open();lot=self.purchase()["lot_id"]
        base={"lot_id":lot,"version":1,"units":11,"unit_revenue":"100","fees":"0","reason":"Test"}
        with self.assertRaises(LedgerError):self.run_action("settle_sale",base)
        with self.assertRaises(LedgerError):self.run_action("settle_sale",base|{"units":1,"fees":"101"})
        self.run_action("price_adjustment",{"lot_id":lot,"version":1,"ask":"2500","reason":"Price change"})
        with self.assertRaisesRegex(LedgerError,"changed"):
            self.run_action("settle_sale",base|{"units":1})
        self.assertEqual(self.ledger.audit()["total"],3)

    def test_concurrent_racing_purchases(self):
        self.open("30000")
        def buy(n):
            try:
                self.ledger.execute("purchase",self.payload(reference=f"RACE-{n}"),"planner",f"race-unique-key-{n:04}")
                return 201
            except LedgerError as e:return e.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(buy,[1,2]))
        self.assertEqual(sorted(results),[201,409])
        self.assertEqual(self.ledger.summary()["available_cash_paise"],1_000_000)

    def test_persistence_and_append_only(self):
        self.open();self.purchase()
        duplicate=Ledger(self.path,clock=lambda:self.now)
        self.assertEqual(duplicate.summary(),self.ledger.summary())
        with closing(sqlite3.connect(self.path)) as db, db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE journal SET cash_delta=0 WHERE seq=1")
            with self.assertRaises(sqlite3.IntegrityError):db.execute("DELETE FROM journal WHERE seq=1")
        self.assertEqual(duplicate.audit()["total"],2)
        self.assertEqual(duplicate.verify_journal()["status"],"verified")
        # Cash reconciliation alone would not notice an illicit ask change.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE lots SET ask=1")
        with self.assertRaisesRegex(LedgerError,"does not match"):
            duplicate.verify_journal()

    def test_invalid_route_and_date(self):
        self.open()
        for patch in [{"product_type":"flight","origin":"Goa"},{"origin":"Mumbai"},{"city":"Other"},
                      {"service_date":"2026-12-19"},{"units":True}]:
            with self.subTest(patch=patch),self.assertRaises(LedgerError):self.purchase(**patch)
        valid=self.purchase(product_type="flight",origin="Delhi")
        self.assertTrue(valid["lot_id"])

    def test_viewer_denied_and_opening_once(self):
        with self.assertRaises(LedgerError):
            self.ledger.execute("initialize",{"budget":"10000"},"viewer","viewer-request-key")
        self.open()
        with self.assertRaisesRegex(LedgerError,"already set"):self.open()
