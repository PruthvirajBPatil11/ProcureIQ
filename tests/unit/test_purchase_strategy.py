from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import unittest
from procure_iq.manager import suppliers, purchase_strategy as h4, opportunities as h3
from procure_iq.manager.buying import load_policy, audit

ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,12,23,8,10,tzinfo=timezone.utc)
TODAY=date(2026,12,23)
P,_=load_policy(ROOT/"configs/manager_buying.json")
BUDGET=100_000_000
OFFER={"key":"hotel|Goa|2027-01-15|h1","choice_group":"hotel|Goa|2027-01-15",
       "supplier":"Mock hotel","city":"Goa","origin":None,"product_type":"hotel","product":"Mock room",
       "service_date":"2027-01-15","lead_days":23,"unit_cost_paise":100_000,"ask_paise":200_000,
       "demand":[2,3]+[20]*18,"net_prices":[100_000,120_000]+[190_000]*18}


class Fixed(suppliers.MockSupplier):
    def __init__(self, **changes):self.changes=changes
    def quote(self,offer,as_of):
        q=super().quote(offer,as_of)
        from dataclasses import asdict
        from hashlib import sha256
        from procure_iq.manager.ledger import canonical
        fields={k:v for k,v in asdict(q).items() if k!="quote_id"}|self.changes
        return suppliers.Quote(**fields,quote_id=sha256(canonical(fields).encode()).hexdigest())


class SupplierTests(unittest.TestCase):
    def test_quote_stable_scope_and_expiry(self):
        adapter=suppliers.MockSupplier()
        q=suppliers.verified_quote(adapter,OFFER,NOW)
        self.assertEqual(q,suppliers.verified_quote(adapter,OFFER,NOW+timedelta(minutes=19)))
        self.assertNotEqual(q,suppliers.verified_quote(adapter,OFFER,NOW+timedelta(minutes=20)))
        self.assertFalse(suppliers.active(q,NOW+timedelta(minutes=20)))
        self.assertFalse(suppliers.active(q,NOW-timedelta(minutes=11)))
        self.assertEqual(q["currency"],"INR")
        self.assertEqual(q["provider"],"mock")

    def test_bad_contract_even_if_rehashed(self):
        for changes in ({"currency":"USD"},{"product_key":"wrong"},{"unit_cost_paise":-1},
                        {"available_units":True},{"lot_step":0},{"expires_at":"2026-12-23T08:09:00+00:00"},
                        {"provenance":"live"}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                suppliers.verified_quote(Fixed(**changes),OFFER,NOW)

    def test_minimum_step_and_available_units(self):
        q=suppliers.verified_quote(Fixed(available_units=12,minimum_units=10,lot_step=5),OFFER,NOW)
        self.assertFalse(suppliers.feasible(q,5));self.assertTrue(suppliers.feasible(q,10))
        self.assertFalse(suppliers.feasible(q,12));self.assertFalse(suppliers.feasible(q,20))
        options,review=h4.review_options([OFFER],BUDGET,"balanced",P,TODAY,NOW,Fixed(available_units=12,minimum_units=10,lot_step=5))
        self.assertEqual(review["counts"]["lot_size_rejected"],2)
        self.assertTrue(all(o["units"]==10 for o in options))

    def test_price_response_fees_and_event_baseline(self):
        e=OFFER|{"event_sensitivity":{"no_event_demand":[2,3]+[18]*18,"uplift_pct":10}}
        low=h4.price_offer(e,95,3);high=h4.price_offer(e,105,3)
        self.assertEqual(low["demand"][:2],e["demand"][:2])
        self.assertTrue(all(a<=b for a,b in zip(high["demand"],e["demand"])))
        self.assertTrue(all(a<=b for a,b in zip(high["net_prices"][:2],e["net_prices"][:2])))
        self.assertEqual(low["event_sensitivity"]["no_event_demand"][0],2)
        self.assertTrue(all(a<=b for a,b in zip(low["event_sensitivity"]["no_event_demand"],low["demand"])))
        self.assertTrue(all(v<=low["ask_paise"]*97//100 for v in low["net_prices"]))

    def test_price_choice_and_exact_ceiling(self):
        opts,review=h4.review_options([OFFER],BUDGET,"balanced",P,TODAY,NOW,Fixed(available_units=30,minimum_units=5,unit_cost_paise=90_000))
        self.assertTrue(opts)
        for o in opts:
            strat=o["purchase_strategy"];ceiling=strat["max_acquisition_paise"]
            self.assertGreaterEqual(ceiling,o["unit_cost_paise"])
            self.assertEqual(len(strat["price_trials"]),3)
            self.assertEqual(strat["buy_now"]["objective_twice_paise"],max(t["objective_twice_paise"] for t in strat["price_trials"] if t["eligible"]))
            self.assertEqual(h4.ceiling(o,BUDGET,P,"balanced"),ceiling)
            self.assertEqual(audit([o],BUDGET,"balanced",P)["expected_contribution_paise"],strat["buy_now"]["expected_contribution_paise"])
            cap=h4.metrics(h4.profits(h3.no_event_position(o)["demand"],o["net_prices"],o["units"],ceiling+1),1)
            self.assertTrue(cap["objective_twice_paise"]<=0 or cap["cvar_paise"]>BUDGET//10 or (ceiling+1)*o["units"]>BUDGET//4)

    def test_wait_and_no_future_quote(self):
        # Wait has no exposure when a future quote breaches the ceiling or
        # cannot fill the whole lot. A same-day/next-day service cannot wait.
        q=suppliers.verified_quote(Fixed(available_units=5,minimum_units=5,unit_cost_paise=100_000),OFFER,NOW)
        o=OFFER|{"units":5,"supplier_quote":q}
        m=h4.wait_comparison(o,BUDGET,P,"balanced",TODAY,200_000)
        self.assertEqual(m["available_scenarios"],8)
        self.assertEqual(m["review_date"],"2026-12-26")
        self.assertEqual(h4.wait_comparison(o,BUDGET,P,"balanced",TODAY,90_000)["available_scenarios"],0)
        self.assertEqual(h4.wait_comparison(o|{"service_date":"2026-12-24"},BUDGET,P,"balanced",TODAY,200_000)["status"],"no_wait_window")

    def test_negative_baseline_no_event_cannot_trigger_buy(self):
        c=OFFER|{"demand":[0,0]+[20]*18,"event_sensitivity":{"no_event_demand":[0]*20,"uplift_pct":10}}
        options,review=h4.review_options([c],BUDGET,"balanced",P,TODAY,NOW,Fixed(available_units=30,minimum_units=5))
        self.assertFalse(options);self.assertEqual(review["counts"]["economic_rejected"],3)

    def test_wait_watchlist_not_a_buy_option(self):
        # More adverse cases than the CVaR tail; not buying with limited access
        # in those cases can improve the modeled wait objective.
        c=OFFER|{"demand":[0,0]+[5]*18}
        opts,review=h4.review_options([c],BUDGET,"aggressive",P,TODAY,NOW,
                        Fixed(available_units=5,minimum_units=5,unit_cost_paise=100_000))
        self.assertFalse(opts)
        self.assertEqual(review["counts"]["wait_lots"],1)
        self.assertEqual(review["watchlist"][0]["units"],5)
