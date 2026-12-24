import copy
from datetime import date,datetime,timedelta,timezone
from fractions import Fraction
from pathlib import Path
import tempfile
import unittest

from procure_iq.manager.performance import (_factor, cohort_learning, training_rows, adjust_offer,
    feedback_for, performance_report, shadow_evaluation, snapshot_hash)
from procure_iq.manager.ledger import Ledger, LedgerError

DAY=date(2027,3,1)
NOW="2027-03-01T10:00:00+00:00"


def fixture(i, origin=None, sold=2, receipts=20_000, service=None, seq=None):
    service=service or (DAY-timedelta(days=30+i)).isoformat()
    unit=10_000
    return {"id":f"lot-{i}", "product_type":"hotel" if origin is None else "flight", "origin":origin,"city":"Goa",
            "units":5,"sold":sold,"expired":5-sold,"service_date":service,"net_receipts_paise":receipts,
            "realized_paise":receipts-5*unit,"unit_cost":unit,"purchase_seq":i+1,
            "last_outcome_seq":seq or 100+i,"last_outcome_at":"2027-02-15T10:00:00+00:00",
            "forecast":{"model_version":"manager-named-hotels-v4","baseline_sold_numerator":100,"baseline_receipts_numerator":1_400_000,
                        "baseline_demand":[5]*20,"baseline_prices":[14000]*20,
                        "generated_at":"2026-12-20T10:00:00+00:00","ledger_revision":0,"as_of":"2026-12-20"}}


class FeedbackTests(unittest.TestCase):
    def test_min_samples_and_dates(self):
        self.assertEqual(_factor([(Fraction(0),str(i)) for i in range(4)],60)[0],100)
        self.assertEqual(_factor([(Fraction(0),"same") for i in range(10)],60)[0],100)
        self.assertEqual(_factor([(Fraction(0),str(i)) for i in range(5)],60)[0],67)
        self.assertEqual(_factor([(Fraction(0),str(i)) for i in range(100)],60)[0],60)

    def test_no_upward_or_zero_sold_price(self):
        self.assertEqual(_factor([(Fraction(2),str(i)) for i in range(10)],70)[0],100)
        rows=[fixture(i,sold=0,receipts=0) for i in range(5)]
        c=cohort_learning(rows)["hotel||Goa"]
        self.assertLess(c["demand_pct"],100);self.assertEqual(c["net_price_pct"],100)
        self.assertEqual(c["price_samples"],0)

    def test_cohort_exact_and_monotonic_scenarios(self):
        rows=[fixture(i,"Delhi") for i in range(5)]
        c=cohort_learning(rows)
        offer={"product_type":"flight","origin":"Delhi","city":"Goa","demand":[5]*20,"net_prices":[14000]*20}
        adjusted=adjust_offer(offer,c)
        self.assertLess(adjusted["learning"]["demand_pct"],100)
        self.assertTrue(all(a<=b for a,b in zip(adjusted["demand"],offer["demand"])))
        self.assertTrue(all(a<=b for a,b in zip(adjusted["net_prices"],offer["net_prices"])))
        self.assertEqual(adjusted["baseline_demand"],offer["demand"])
        self.assertEqual(feedback_for(offer|{"origin":"Mumbai"},c)["demand_pct"],100)

    def test_point_in_time_filters_and_hash(self):
        base=fixture(1)
        future_service=fixture(2,service=DAY.isoformat())
        future_closure=fixture(3,seq=500)
        manual=fixture(4);manual["forecast"]=None
        old=fixture(5,service=(DAY-timedelta(days=366)).isoformat())
        open_lot=fixture(6);open_lot["expired"]=0
        future_timestamp=fixture(7);future_timestamp["last_outcome_at"]="2027-03-02T00:00:00+00:00"
        rows=training_rows([base,future_service,future_closure,manual,old,open_lot,future_timestamp],DAY,200,NOW)
        self.assertEqual(rows,[base])
        self.assertEqual(snapshot_hash(rows),snapshot_hash(list(reversed(rows))))
        altered=copy.deepcopy(base);altered["sold"]+=1
        self.assertNotEqual(snapshot_hash(rows),snapshot_hash([altered]))

    def test_shadow_uses_only_earlier_outcomes(self):
        prior=[fixture(i) for i in range(5)]
        target=fixture(20);target["forecast"]|={"as_of":"2027-02-20","generated_at":"2027-02-20T10:00:00+00:00",
                                              "ledger_revision":200}
        target["service_date"]="2027-02-25";target["last_outcome_at"]="2027-02-26T10:00:00+00:00"
        # Without earlier journal revisions no correction may be inferred.
        blocked=copy.deepcopy(target);blocked["forecast"]["ledger_revision"]=50
        self.assertEqual(shadow_evaluation(prior+[blocked],[blocked])["evaluated_lots"],0)
        out=shadow_evaluation(prior+[target],[target])
        self.assertEqual(out["evaluated_lots"],1)
        self.assertLess(out["adjusted_contribution_mae_paise"],out["baseline_contribution_mae_paise"])
        other=copy.deepcopy(target);other["forecast"]["model_version"]="manager-history-quantile-v2"
        self.assertEqual(shadow_evaluation(prior+[other],[other])["evaluated_lots"],0)


class AccountingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.clock=datetime(2026,12,20,8,tzinfo=timezone.utc)
        self.ledger=Ledger(Path(tmp.name)/"ledger.db",lambda:self.clock)
        self.ledger.execute("initialize",{"budget":"100000"},"planner","initialize-test-0001")

    def test_manual_accounting_exclusion_and_expiry_attribution(self):
        p=self.ledger.execute("purchase",{"reference":"MANUAL-P","product_type":"hotel","city":"Goa","origin":None,
            "supplier":"Demo","product":"Room","service_date":"2026-12-21","units":10,"unit_cost":"1000","ask":"1500"},
            "planner","manual-purchase-0001")
        lot=p["lot_id"]
        self.ledger.execute("settle_sale",{"lot_id":lot,"version":1,"reason":"Test","units":5,"unit_revenue":"1500","fees":"100"},
                            "planner","settlement-test-0001")
        partial=performance_report(self.ledger)
        self.assertEqual(partial["metrics"]["realized_net_paise"],240000)
        self.assertEqual(partial["learning"]["eligible_closed_lots"],0)
        self.assertEqual(partial["metrics"]["mature_lots"],0)
        self.clock=datetime(2026,12,22,8,tzinfo=timezone.utc)
        self.ledger.execute("expire",{"lot_id":lot,"version":2,"reason":"Test expiry"},"planner","expiry-test-0000001")
        result=performance_report(self.ledger)
        self.assertEqual(result["metrics"]["realized_net_paise"],-260000)
        self.assertEqual(result["metrics"]["settled_contribution_paise"],240000)
        self.assertEqual(result["metrics"]["expired_cost_paise"],500000)
        self.assertEqual(result["metrics"]["mature_lots"],1)
        self.assertEqual(result["metrics"]["mature_modeled_lots"],0)
        self.assertIsNone(result["metrics"]["contribution_mae_paise"])
        self.assertEqual(result["mature_cohorts"][0]["realized_paise"],-260000)
        self.assertEqual(result["learning"]["eligible_closed_lots"],0)
        self.assertEqual(performance_report(self.ledger,"Delhi")["lot_history"]["total"],0)

    def test_rejects_corrupt_materialized_state(self):
        with self.ledger.transaction(write=True) as db:
            db.execute("DROP TRIGGER journal_no_update")
            db.execute("UPDATE journal SET realized_delta=123")
        with self.assertRaises(LedgerError):performance_report(self.ledger)


