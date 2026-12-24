from datetime import date, datetime, timezone, timedelta
from pathlib import Path
import unittest

import numpy as np

from procure_iq.manager import replay as h6, buying, suppliers

ROOT=Path(__file__).resolve().parents[2]
P,_=buying.load_policy(ROOT/"configs/manager_buying.json")


class ReplayTests(unittest.TestCase):
    def test_history_uses_only_strictly_earlier_observations(self):
        a=np.arange(100,dtype=float).reshape(100,1,1,1)
        day=date(2026,7,1)
        profile=h6.history_profile(a,50,0,0,day,30)
        self.assertEqual(profile["values"],[35.5])
        self.assertEqual(profile["latest_observation"],"2026-05-31")
        a[50:]=1e9
        self.assertEqual(h6.history_profile(a,50,0,0,day,30),profile)

    def test_seasonal_annual_excludes_unmatured_labels(self):
        y=np.zeros((800,1,1,5))
        y[400:]=1e9
        # d=765, lead=365, label cutoff at index 400 exclusive
        q=h6.seasonal_prediction(y,765,0,0,365)
        self.assertTrue(np.all(q==0))
        with self.assertRaises(ValueError):
            h6.seasonal_prediction(y,365,0,0,365)

    def test_archive_quote_never_pools_and_uses_cutoff(self):
        p={"product_type":"hotel","origin":"","city":"Goa","product_id":"x",
           "display_name":"hotel","supplier_a":"a","supplier_b":"b"}
        day=date(2026,7,1);cut=day-timedelta(days=7)
        c,q=h6.base_offer(p,day,7,[200,4,300,6],P)
        self.assertEqual(q,("b",300,6))
        adapter=h6.ArchiveQuote({c["key"]:q},cut)
        now=datetime.combine(cut,datetime.min.time(),timezone.utc)
        quote=suppliers.verified_quote(adapter,c,now)
        self.assertTrue(suppliers.feasible(quote,5))
        self.assertFalse(suppliers.feasible(quote,10))
        with self.assertRaises(ValueError):adapter.quote(c,now+timedelta(days=1))
        self.assertIsNone(h6.base_offer(p,day,7,[200,3,300,4],P)[1])

    def position(self):
        return {"key":"hotel|Goa|1","choice_group":"hotel|Goa|1","product_type":"hotel",
                "product_id":"h1","product":"hotel","city":"Goa","origin":None,"supplier":"b",
                "service_date":"2026-07-01","units":5,"unit_cost_paise":1000,"capital_paise":5000,
                "ask_paise":4000,"demand":[6]*20,"net_prices":[3000]*20,"scenario_profits_paise":[10000]*20}

    def test_settlement_fees_expiry_markdown_and_stress(self):
        o=self.position()
        r=h6.settlement(o,(3,3000,2),3)
        self.assertEqual((r["sold"],r["expired"],r["proceeds"],r["contribution"]),(3,2,8730,3730))
        self.assertEqual(r["blocked_coverage_upper_bound"],2)
        self.assertLess(h6.settlement(o,(3,3000,2),3,stress=True)["contribution"],r["contribution"])
        self.assertEqual(h6.settlement(o,(0,3000,2),3)["contribution"],-5000)
        self.assertEqual(h6.settlement(o,(6,3000,2),3)["prebuy_stockout"],1)

    def test_no_early_revenue_no_duplicates_and_cash_reconcile(self):
        book=h6.ReplayBook(100000);o=self.position()
        day=date(2026,6,24)
        book.buy(day,[o],100000,P)
        self.assertEqual((book.cash,book.outstanding),(95000,5000))
        with self.assertRaises(ValueError):book.buy(day,[o],95000,P)
        def lookup(o,cutoff):
            self.assertGreaterEqual(cutoff,date(2026,7,2))
            return (3,3000,2)
        book.settle_due(date(2026,7,1),lookup,P)
        self.assertEqual(book.cash,95000)
        book.settle_due(date(2026,7,2),lookup,P)
        self.assertEqual((book.cash,book.outstanding,book.realized),(103730,0,3730))
        book.settle_due(date(2026,7,3),lookup,P)
        self.assertEqual(book.cash,103730)

    def test_no_buy_common_denominator_and_reconciled_inventory(self):
        book=h6.ReplayBook(100000)
        result=h6.summarize(book,{"2026-07-01":{"net_requests":10,"rejected_requests":3,"product_dates_with_rejections":1}})
        self.assertEqual(result["prebuy_request_coverage"],0)
        self.assertIsNone(result["utilization"])
        self.assertEqual(result["uncovered_request_proxy"],10)
        self.assertEqual(result["ending_cash_paise"],100000)

if __name__=="__main__":unittest.main()
