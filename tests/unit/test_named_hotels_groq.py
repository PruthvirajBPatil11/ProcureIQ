from collections import Counter
from datetime import date,datetime,timezone
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from procure_iq.manager.buying import BuyingEngine, candidates, load_policy, make_options, audit
from procure_iq.manager.calendar import CalendarReview
from procure_iq.manager.explanations import Narrator, SECTIONS
from procure_iq.manager.hotels import load_hotels
from procure_iq.manager.ledger import Ledger, LedgerError, CITIES
from procure_iq.manager.market import signal_context

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/"datasets/india_market_calendar/v1"
HOTELS=ROOT/"datasets/hotel_catalog/v1"
POLICY=ROOT/"configs/manager_buying.json"
TODAY=date(2026,12,20)

class NamedHotelTests(unittest.TestCase):
    def test_catalog_and_integrity(self):
        h,rows=load_hotels(HOTELS)
        self.assertEqual(len(h),64)
        self.assertEqual(Counter(r["city"] for r in rows),Counter({c:3 for c in CITIES}))
        with TemporaryDirectory() as tmp:
            dest=Path(tmp)/"catalog";shutil.copytree(HOTELS,dest)
            with (dest/"hotels.csv").open("a") as fp:fp.write("tamper")
            with self.assertRaises(LedgerError):load_hotels(dest)

    def test_named_alternatives_equal_city_demand(self):
        _,rows=load_hotels(HOTELS);p,_=load_policy(POLICY)
        _,ci,ri=signal_context(DATA,TODAY,"monthly","Goa")
        offers=candidates(TODAY,"monthly",0,"Goa",p,ci,ri,set(),focus_date="2026-12-31",hotels=rows)
        hotel=[o for o in offers if o["product_type"]=="hotel"]
        self.assertEqual(len(hotel),3)
        self.assertEqual(len({o["choice_group"] for o in hotel}),1)
        self.assertEqual(len({tuple(o["demand"]) for o in hotel}),1)
        self.assertTrue(all(o["hotel"]["hotel_name"] in o["product"] for o in hotel))
        self.assertFalse([o for o in candidates(TODAY,"monthly",0,"Goa",p,ci,ri,{hotel[0]["choice_group"]},focus_date="2026-12-31",hotels=rows) if o["product_type"]=="hotel"])
        options=make_options(hotel,100_000_000,p)
        bykey={o["key"]:o for o in options}
        if len(bykey)>1:
            with self.assertRaisesRegex(ValueError,"Lot uniqueness"):audit(list(bykey.values())[:2],100_000_000,"aggressive",p)

    def test_festival_season_reasons_and_groq(self):
        with TemporaryDirectory() as tmp:
            ledger=Ledger(Path(tmp)/"ledger.sqlite3",lambda:datetime(2026,12,20,8,tzinfo=timezone.utc))
            ledger.execute("initialize",{"budget":"1000000"},"planner","init-narrate-0001")
            engine=BuyingEngine(ledger,CalendarReview(DATA),POLICY)
            plan=engine.generate("1000000","monthly",0,"Goa","balanced","planner","plan-narrate-0001","2026-12-25")
            self.assertTrue(plan["positions"])
            self.assertTrue(any(c.get("hotel") for c in plan["positions"]))
            for c in plan["positions"]:
                self.assertEqual(c["season_context"]["month_name"],"December")
                self.assertEqual({x["section"] for x in c["explanation"]},set(SECTIONS))
                self.assertIn("₹",str(c["explanation"]))
                self.assertTrue(c["festival_context"])
                self.assertTrue(any("calendar" in e["scope"] or e["scope"]=="local" for e in c["festival_context"]))
            before=json.dumps(plan,sort_keys=True)
            def editor(payload,key):
                self.assertEqual(key,"private-test-key")
                prompt=payload["messages"][1]["content"]
                for forbidden in ("private-test-key","capital_paise", "budget_paise","unit_cost","hotel_name","₹"):
                    self.assertNotIn(forbidden,prompt)
                return {"rows":[{"id":i,"style":1,"order":["economics","season","festival","risk"]} for i in range(len(plan["positions"]))]}
            with patch.dict(os.environ,{"GROQ_API_KEY":"private-test-key","GROQ_MODEL":"llama-3.3-70b-versatile"}):
                result=Narrator(editor).explain(plan)
                self.assertEqual(result["mode"],"groq_edited_verified_facts")
                self.assertEqual(result["rows"][0]["sections"][0]["section"],"economics")
                bad=Narrator(lambda *_:{"rows":[{"id":99,"style":1,"order":list(SECTIONS)}]}).explain(plan)
                self.assertEqual(bad["mode"],"verified_plain_language")
                failed=Narrator(lambda *_: (_ for _ in ()).throw(TimeoutError())).explain(plan)
                self.assertEqual(failed["mode"],"verified_plain_language")
            with patch.dict(os.environ,{"GROQ_API_KEY":""}):
                self.assertEqual(Narrator(editor).explain(plan)["mode"],"verified_plain_language")
            self.assertEqual(json.dumps(plan,sort_keys=True),before)
            receipt=engine.approve(plan["plan_id"],"planner","approve-narrate-0001")
            self.assertFalse(receipt["execution_authorized"])
            self.assertEqual(ledger.verify_journal()["lots"],len(plan["positions"]))
