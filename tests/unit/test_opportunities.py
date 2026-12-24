"""H3 deterministic event source gating, bounded sensitivity and ranks."""
import unittest
from datetime import date, datetime, timedelta, timezone
from procure_iq.agents.live_feed.contracts import StoredSignal, BatchStatus, LiveView
from procure_iq.manager import opportunities as h3
from procure_iq.manager.buying import screened_options, load_policy, make_options
from pathlib import Path

NOW=datetime(2026,12,23,8,tzinfo=timezone.utc)
DAY=NOW.date()
END=date(2027,3,23)
SERVICE=date(2027,1,28)
ROOT=Path(__file__).resolve().parents[2]


def record(**kw):
    values=dict(provider="predicthq",source_id="fixture",city="Chandigarh",title="Fixture conference",
        category="conferences",starts=SERVICE,ends=SERVICE,priority="event_review",reason="fixture",
        provider_rank=95,provider_updated_at=NOW-timedelta(hours=2),source_reference=h3.SOURCE,
        retrieved_at=NOW-timedelta(hours=1),first_seen_at=NOW-timedelta(hours=1),stale=False,batch_status="ok")
    return StoredSignal(**(values|kw))


def feed(rows, **kw):
    scopes=[]
    for city in {r.city for r in rows}:
        r=next(r for r in rows if r.city==city)
        scopes.append(BatchStatus(provider="predicthq",city=city,snapshot_at=r.retrieved_at,
            last_attempt_at=r.retrieved_at,snapshot_status=r.batch_status,last_attempt_status=r.batch_status,
            snapshot_records=len(rows),stale=r.stale))
    return LiveView(**(dict(status="available",generated_at=NOW,providers=scopes,cities=list({r.city for r in rows}),
                      total=len(rows),offset=0,limit=100,records=rows)|kw))


def offer(**kw):
    return dict(key="hotel|a",choice_group="group",product="Hotel A",product_type="hotel",city="Chandigarh",supplier="mock",service_date=SERVICE.isoformat(),
        unit_cost_paise=10000,demand=[0,5]+[20]*18,net_prices=[20000]*20,
        history_forecast={"calendar_flags":[0,0,0],"future_sold_out_probability":.8,
        "history_profile":{"available_units":3,"booked_cumulative":40,"rejected_cumulative":10}})|kw


class OpportunityTests(unittest.TestCase):
    def snapshot(self,rows,**kw):
        return h3.snapshot(feed(rows,**kw),NOW,DAY,END,"all")

    def test_source_gates(self):
        self.assertEqual(len(self.snapshot([record()])["events"]),1)
        for kw in ({"stale":True},{"batch_status":"partial"},{"provider_rank":None},
                   {"provider_rank":59},{"priority":"monitor"},{"category":"public-holidays"},
                   {"retrieved_at":NOW-timedelta(hours=25),"first_seen_at":NOW-timedelta(hours=25)},
                   {"provider_updated_at":NOW+timedelta(hours=1)},
                   {"starts":date(2027,2,20),"ends":date(2027,2,20)}):
            with self.subTest(kw=kw):self.assertEqual(self.snapshot([record(**kw)])["events"],[])
        self.assertEqual(self.snapshot([record()],total=2)["status"],"truncated")
        self.assertEqual(h3.snapshot(None,NOW,DAY,END,"all")["events"],[])

    def test_exact_scope_dedup_non_additive_and_calendar_overlap(self):
        r=record();self.assertEqual(len(self.snapshot([r,r])["events"]),1)
        self.assertEqual(self.snapshot([r,record(city="Delhi")])["events"],[])
        self.assertEqual(self.snapshot([r,record(title="Conflicting event")])["events"],[])
        e=self.snapshot([r,record(source_id="another",provider_rank=80)])["events"]
        a=h3.adjust(offer(),e,DAY)
        self.assertEqual(a["event_sensitivity"]["uplift_pct"],10)
        self.assertEqual(a["demand"][:2],[0,5])
        self.assertEqual(a["demand"][2:], [22]*18)
        self.assertEqual(a["net_prices"],offer()["net_prices"])
        self.assertEqual(a["unit_cost_paise"],offer()["unit_cost_paise"])
        for city,service in (("Delhi",SERVICE),("Chandigarh",SERVICE+timedelta(days=1))):
            self.assertEqual(h3.adjust(offer(city=city,service_date=service.isoformat()),e,DAY)["event_sensitivity"]["uplift_pct"],0)
        c=offer();c["history_forecast"]["calendar_flags"]=[1,0,0]
        self.assertEqual(h3.adjust(c,e,DAY)["event_sensitivity"]["reason"],"calendar_overlap")

    def test_date_candidates_one_per_month(self):
        events=self.snapshot([record(),record(source_id="lower",starts=date(2027,1,25),ends=date(2027,1,25),provider_rank=65)])["events"]
        self.assertEqual(h3.event_dates(events,"Chandigarh",date(2027,1,1),date(2027,2,1),DAY),[SERVICE])
        self.assertEqual(h3.event_dates(events,"Delhi",date(2027,1,1),date(2027,2,1),DAY),[])

    def test_ranking_does_not_force_purchase_or_double_count_best_product(self):
        policy,_=load_policy(ROOT/"configs/manager_buying.json")
        options,best=screened_options([offer(),offer(key="hotel|b",demand=[0,0]+[7]*18)],10_000_000,"balanced",policy)
        self.assertGreater(len(options),len(best));self.assertEqual(len(best),2)
        self.assertEqual(best[0]["key"],"hotel|a")
        self.assertGreater(best[0]["opportunity"]["scarcity_bonus_bp"],0)
        self.assertGreater(best[0]["opportunity"]["archive_availability_penalty_bp"],0)
        self.assertEqual(best[0]["opportunity"]["quote_status"],"modeled_not_confirmed")
        self.assertEqual([o["opportunity"]["rank"] for o in best],[1,2])

    def test_no_uplift_only_options(self):
        policy,_=load_policy(ROOT/"configs/manager_buying.json")
        e=self.snapshot([record()])["events"]
        # Below break-even with 20 requests at cost 20; raises contribution to
        # positive only if event increases eligible sizes. No speculative admission.
        bad=offer(demand=[0,0]+[19]*18,unit_cost_paise=17500,net_prices=[20000]*20)
        boosted=make_options([h3.adjust(bad,e,DAY)],10_000_000,policy)
        self.assertIn(20,[o["units"] for o in boosted])
        options,_=screened_options([bad],10_000_000,"balanced",policy,e,DAY)
        self.assertNotIn(20,[o["units"] for o in options])
        self.assertTrue(all(sum(h3.no_event_position(o)["scenario_profits_paise"])>0 for o in options))
