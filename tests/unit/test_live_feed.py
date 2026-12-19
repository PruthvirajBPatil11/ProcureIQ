from contextlib import closing
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import Mock

from procure_iq.agents.live_feed.contracts import load_settings
from procure_iq.agents.live_feed.http import ProviderError, get_json
from procure_iq.agents.live_feed.ingest import poll
from procure_iq.agents.live_feed.providers import fetch_events, fetch_weather
from procure_iq.agents.live_feed.store import append_batch, latest, verify_history

ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,12,19,12,tzinfo=timezone.utc)
SETTINGS=load_settings(ROOT/"configs/live_events.yaml")
CITY="Bengaluru"


def phq_event(**changes):
    return dict(id="fixture-event-1",title="MOCK conference",country="IN",category="conferences",
                state="active",start="2026-12-20T03:00:00Z",end="2026-12-20T12:00:00Z",
                local_rank=75,phq_attendance=200,updated="2026-12-19T10:00:00Z")|changes


def page(items,next_url=None,overflow=False):
    return dict(results=items,count=len(items),next=next_url,overflow=overflow)


def weather():
    return {"utc_offset_seconds":19800,"daily_units":{"precipitation_sum":"mm","wind_gusts_10m_max":"km/h"},
            "daily":{"time":[(NOW.date()+timedelta(days=i)).isoformat() for i in range(7)],
                     "weather_code":[0,95,3,3,3,3,3],"precipitation_sum":[0,30,0,0,0,0,0],
                     "wind_gusts_10m_max":[20,60,20,20,20,20,20]}}


class ProviderTests(unittest.TestCase):
    def test_predicthq_signed_header_pagination_never_follows_url(self):
        request=Mock(side_effect=[page([phq_event()],"https://malicious.invalid/steal"),
                                  page([phq_event(),phq_event(id="e2")])])
        result=fetch_events(CITY,SETTINGS,NOW,"test-secret",request=request)
        self.assertEqual(len(result.records),2)
        self.assertFalse(result.partial)
        self.assertEqual(result.records[0].priority,"event_review")
        self.assertEqual([c.args[0] for c in request.call_args_list],["predicthq","predicthq"])
        self.assertEqual(request.call_args_list[1].args[1]["offset"],50)
        self.assertEqual(request.call_args.args[2],{"Authorization":"Bearer test-secret"})

    def test_event_uses_ist_and_source_scope(self):
        event=phq_event(start="2026-12-19T20:00:00Z",end="2026-12-19T23:00:00Z",local_rank=None)
        out=fetch_events(CITY,SETTINGS,NOW,"key",request=Mock(return_value=page([event])))
        self.assertEqual(str(out.records[0].starts),"2026-12-20")
        self.assertEqual(out.records[0].priority,"monitor")
        self.assertIsNone(out.records[0].provider_rank)

    def test_page_cap_and_overflow_are_partial(self):
        settings=SETTINGS.model_copy(update={"event_max_pages":1})
        out=fetch_events(CITY,settings,NOW,"key",
                         request=Mock(return_value=page([phq_event()],"next",True)))
        self.assertTrue(out.partial)

    def test_invalid_event_rejected_with_partial_valid_rows(self):
        result=fetch_events(CITY,SETTINGS,NOW,"key",request=Mock(return_value=page([
            phq_event(),phq_event(id="bad",country="US"),phq_event(id="bad2",state="deleted")])))
        self.assertEqual(result.rejected,2)
        self.assertEqual(len(result.records),1)
        self.assertTrue(result.partial)

    def test_duplicate_changed_event_is_partial(self):
        result=fetch_events(CITY,SETTINGS,NOW,"key",request=Mock(return_value=page([
            phq_event(),phq_event(title="changed")])) )
        self.assertEqual(len(result.records),1)
        self.assertTrue(result.partial)

    def test_missing_page_contract_is_failure_not_empty(self):
        with self.assertRaises(ProviderError):
            fetch_events(CITY,SETTINGS,NOW,"key",request=Mock(return_value={}))

    def test_weather_uses_demo_and_commercial_endpoint(self):
        request=Mock(return_value=weather())
        out=fetch_weather(CITY,SETTINGS,NOW,"demo",request=request)
        self.assertEqual(len(out.records),7)
        self.assertEqual(out.records[1].priority,"weather_review")
        self.assertEqual(request.call_args.args[0],"weather_demo")
        self.assertNotIn("apikey",request.call_args.args[1])
        fetch_weather(CITY,SETTINGS,NOW,"commercial","private",request=request)
        self.assertEqual(request.call_args.args[0],"weather_commercial")
        self.assertEqual(request.call_args.args[1]["apikey"],"private")

    def test_weather_wrong_units_fail_closed(self):
        data=weather()
        data["daily_units"]["precipitation_sum"]="inch"
        with self.assertRaises(ProviderError):
            fetch_weather(CITY,SETTINGS,NOW,"demo",request=Mock(return_value=data))

    def test_weather_missing_value_partial_not_zero(self):
        data=weather()
        data["daily"]["precipitation_sum"][1]=None
        out=fetch_weather(CITY,SETTINGS,NOW,"demo",request=Mock(return_value=data))
        self.assertTrue(out.partial)
        self.assertEqual(len(out.records),6)
        self.assertEqual(out.rejected,1)


class TransportTests(unittest.TestCase):
    def test_retry_network_and_success(self):
        opener=Mock()
        opener.open.side_effect=[URLError("secret URL"),io.BytesIO(b'{"ok":true}')]
        sleep=Mock()
        result=get_json("predicthq",{},{"Authorization":"Bearer private"},SETTINGS,
                        opener=opener,sleep=sleep)
        self.assertEqual(result,{"ok":True})
        sleep.assert_called_once_with(1)

    def test_auth_failure_does_not_retry_or_leak_secret(self):
        opener=Mock()
        opener.open.side_effect=HTTPError("https://provider.invalid/?apikey=secret",401,
                                         "secret",{},io.BytesIO())
        with self.assertRaisesRegex(ProviderError,"^provider HTTP 401$"):
            get_json("weather_commercial",{"apikey":"secret"},{},SETTINGS,opener=opener,sleep=Mock())
        self.assertEqual(opener.open.call_count,1)

    def test_long_retry_after_defers(self):
        opener=Mock()
        opener.open.side_effect=HTTPError("https://provider.invalid",429,"limit",
                                         {"Retry-After":"120"},io.BytesIO())
        sleep=Mock()
        with self.assertRaisesRegex(ProviderError,"retry later"):
            get_json("weather_demo",{}, {},SETTINGS,opener=opener,sleep=sleep)
        sleep.assert_not_called()

    def test_nonfinite_oversized_and_unknown_endpoint(self):
        for raw in (b'{"x":NaN}',b"x"*2_000_001):
            opener=Mock()
            opener.open.return_value=io.BytesIO(raw)
            with self.assertRaises(ProviderError):
                get_json("weather_demo",{}, {},SETTINGS,opener=opener)
        with self.assertRaises(ProviderError):
            get_json("https://malicious.invalid",{}, {},SETTINGS)


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"live.sqlite3"

    def records(self):
        return fetch_weather(CITY,SETTINGS,NOW,"demo",request=Mock(return_value=weather())).records

    def test_empty_read_does_not_create_db(self):
        self.assertEqual(latest(self.path,SETTINGS,NOW,city=CITY).status,"not_initialized")
        self.assertFalse(self.path.exists())

    def test_repeat_snapshots_first_seen_and_revision(self):
        records=self.records()
        append_batch(self.path,"weather",CITY,NOW,"ok",records,weather_mode="demo")
        revised=[r.model_copy(update={"title":"revised fixture"}) for r in records]
        append_batch(self.path,"weather",CITY,NOW+timedelta(hours=1),"ok",revised,weather_mode="demo")
        view=latest(self.path,SETTINGS,NOW+timedelta(hours=2),city=CITY)
        self.assertEqual(view.total,7)
        self.assertEqual(view.records[0].first_seen_at,NOW)
        self.assertEqual(view.records[0].retrieved_at,NOW+timedelta(hours=1))
        self.assertEqual(view.records[0].title,"revised fixture")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0],14)

    def test_failed_refresh_retains_previous_and_marks_stale(self):
        append_batch(self.path,"weather",CITY,NOW,"ok",self.records(),weather_mode="demo")
        append_batch(self.path,"weather",CITY,NOW+timedelta(hours=1),"failed",
                     error="provider connection failure",weather_mode="demo")
        view=latest(self.path,SETTINGS,NOW+timedelta(hours=2),city=CITY)
        self.assertEqual(view.total,7)
        self.assertTrue(view.records[0].stale)
        self.assertEqual(view.providers[0].last_attempt_status,"failed")

    def test_freshness_expiry_and_pagination(self):
        append_batch(self.path,"weather",CITY,NOW,"ok",self.records(),weather_mode="demo")
        r=latest(self.path,SETTINGS,NOW+timedelta(hours=13),city=CITY,limit=2)
        self.assertTrue(r.providers[0].stale)
        self.assertEqual(len(r.records),2)
        self.assertGreater(r.total,2)

    def test_valid_empty_snapshot_removes_old_rows_without_claiming_cancellation(self):
        append_batch(self.path,"weather",CITY,NOW,"ok",self.records(),weather_mode="demo")
        append_batch(self.path,"weather",CITY,NOW+timedelta(hours=1),"ok",[],weather_mode="demo")
        self.assertEqual(latest(self.path,SETTINGS,NOW+timedelta(hours=2),city=CITY).total,0)

    def test_corruption_rejected(self):
        append_batch(self.path,"weather",CITY,NOW,"ok",self.records(),weather_mode="demo")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE records SET payload='{}'")
        with self.assertRaises(ValueError):
            latest(self.path,SETTINGS,NOW,city=CITY)

    def test_missing_keys_no_network_and_not_fabricated(self):
        request=Mock()
        receipts=poll(self.path,SETTINGS,[CITY],["weather","predicthq"],"commercial",
                      environ={},clock=lambda:NOW,request=request)
        request.assert_not_called()
        self.assertEqual([r["status"] for r in receipts],["skipped","skipped"])
        self.assertEqual(latest(self.path,SETTINGS,NOW,city=CITY).status,"no_successful_snapshot")

    def test_invalid_token_no_network(self):
        req=Mock()
        receipt=poll(self.path,SETTINGS,[CITY],["predicthq"],None,
                     environ={"PREDICTHQ_TOKEN":"abc\nsecret"},clock=lambda:NOW,request=req)[0]
        self.assertEqual(receipt["status"],"skipped")
        req.assert_not_called()
        self.assertNotIn("secret",json.dumps(receipt))

    def test_provider_payload_persists_without_credentials(self):
        result=poll(self.path,SETTINGS,[CITY],["predicthq"],None,
                    environ={"PREDICTHQ_TOKEN":"private-token"},clock=lambda:NOW,
                    request=Mock(return_value=page([phq_event()])))
        self.assertEqual(result[0]["status"],"ok")
        self.assertEqual(latest(self.path,SETTINGS,NOW,city=CITY,provider="predicthq").total,1)
        self.assertNotIn(b"private-token",self.path.read_bytes())

    def test_all_bad_records_do_not_publish_empty_success(self):
        receipt=poll(self.path,SETTINGS,[CITY],["predicthq"],None,
                     environ={"PREDICTHQ_TOKEN":"token"},clock=lambda:NOW,
                     request=Mock(return_value=page([phq_event(country="US")])))[0]
        self.assertEqual(receipt["status"],"failed")
        self.assertEqual(receipt["rejected"],1)

    def test_auth_failure_defers_remaining_city_requests(self):
        req=Mock(side_effect=ProviderError("provider HTTP 401"))
        results=poll(self.path,SETTINGS,[CITY,"Mumbai"],["predicthq"],None,
                     environ={"PREDICTHQ_TOKEN":"token"},clock=lambda:NOW,request=req)
        self.assertEqual([r["status"] for r in results],["failed","skipped"])
        req.assert_called_once()

    def test_verify_history_audits_prior_nonlatest_batch(self):
        append_batch(self.path,"weather",CITY,NOW,"ok",self.records(),weather_mode="demo")
        append_batch(self.path,"weather",CITY,NOW+timedelta(hours=1),"ok",self.records(),weather_mode="demo")
        receipt=verify_history(self.path)
        self.assertEqual(receipt["batches"],2)
        self.assertEqual(receipt["stored_observations"],14)
        self.assertEqual(receipt["distinct_scoped_source_ids"],7)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE records SET payload='{}' WHERE batch_id=1")
        self.assertEqual(latest(self.path,SETTINGS,NOW+timedelta(hours=2),city=CITY).total,7)
        with self.assertRaises(ValueError):
            verify_history(self.path)
