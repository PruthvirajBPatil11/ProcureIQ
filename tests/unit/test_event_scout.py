from datetime import date
from decimal import Decimal
import unittest

from procure_iq.agents.event_scout.contracts import Notice, ScoutSettings
from procure_iq.agents.event_scout.scout import build_snapshot, parse_notices, priority
from procure_iq.data.contracts import MarketEvent


DAY = date(2026,9,20)


def event(**changes):
    return MarketEvent.model_validate(dict(event_id="e1",city="Delhi",kind="scheduled_surge",
        starts="2026-09-23",ends="2026-09-24",known_at="2026-09-20T00:00:00Z",
        demand_multiplier=2.8,price_multiplier=1.35)|changes)


def row(**changes):
    return dict(row_id="hotel:2026-09-23:3",product_id="hotel",product_type="hotel",
                city="Delhi",service_date="2026-09-23",known_event_count="1",rank="1",
                qualified="True",demand_p50="5",price_p50="150",market_quote="100")|changes


def notice(**changes):
    return dict(notice_id="n1",title="Example operator assertion",city="Delhi",kind="conference",
                starts="2026-09-23",ends="2026-09-24",published_at="2026-09-19T10:00:00Z",
                first_seen_at="2026-09-20T00:00:00Z",source_url="https://example.invalid/notice")|changes


class ScoutTests(unittest.TestCase):
    def snap(self, rows, events, notices=(), settings=None):
        return build_snapshot(DAY,rows,events,notices,settings or ScoutSettings(),"USD")

    def test_inclusive_announcement_and_service_boundary(self):
        snap=self.snap([row()],[event()])
        self.assertEqual(snap.unique_affected_rows,1)
        self.assertEqual(snap.events[0].priority,"surge_review")
        self.assertEqual(snap.events[0].preview[0].demand_p50,Decimal(5))
        self.assertIsNone(snap.events[0].confidence)

    def test_future_event_not_visible(self):
        later=event(known_at="2026-09-20T00:00:01Z")
        self.assertEqual(self.snap([row(known_event_count="0")],[later]).events,[])

    def test_future_notice_not_visible_even_if_published(self):
        n=Notice.model_validate(notice(first_seen_at="2026-09-20T00:00:01Z"))
        self.assertFalse(self.snap([row(known_event_count="0")],[],[n]).events)

    def test_no_leakage_from_future_event_changes(self):
        one=event(known_at="2026-09-21T00:00:00Z")
        two=event(known_at="2026-09-21T00:00:00Z",demand_multiplier=9)
        self.assertEqual(self.snap([row(known_event_count="0")],[one]),
                         self.snap([row(known_event_count="0")],[two]))

    def test_mismatch_fails_even_for_screened_out_row(self):
        with self.assertRaisesRegex(ValueError,"visibility mismatch"):
            self.snap([row(known_event_count="0",rank="",qualified="False")],[event()])

    def test_no_cross_city_or_nonoverlapping_service_match(self):
        snap=self.snap([row(city="Mumbai",known_event_count="0"),
                        row(row_id="other",service_date="2026-09-25",known_event_count="0")],[event()])
        self.assertEqual(snap.unique_affected_rows,0)
        self.assertEqual(len(snap.events),1)

    def test_overlap_deduplicates_total_not_per_event(self):
        snap=self.snap([row(known_event_count="2")],[event(),event(event_id="e2")],
                       [Notice.model_validate(notice())])
        self.assertEqual(snap.unique_affected_rows,1)
        self.assertEqual(sum(e.affected_rows for e in snap.events),3)
        n=next(e for e in snap.events if e.provenance=="operator_asserted_unverified")
        self.assertIsNone(n.demand_multiplier)
        self.assertEqual(n.priority,"unverified_notice")

    def test_expired_and_outside_horizon_excluded(self):
        snap=self.snap([], [event(starts="2026-09-18",ends="2026-09-19"),
                            event(event_id="e2",starts="2026-11-05",ends="2026-11-06")])
        self.assertFalse(snap.events)

    def test_horizon_does_not_change_visibility_audit(self):
        with self.assertRaisesRegex(ValueError,"visibility mismatch"):
            self.snap([row(known_event_count="0")],[event()],settings=ScoutSettings(lookahead_days=1))

    def test_disruption_takes_precedence_over_surge(self):
        self.assertEqual(priority(event(demand_multiplier=.75,price_multiplier=1.5),ScoutSettings())[0],
                         "disruption_review")
        self.assertEqual(priority(event(demand_multiplier=1.01,price_multiplier=1.01),ScoutSettings())[0],
                         "monitor")

    def test_notice_duplicate_and_unknown_city_rejected(self):
        with self.assertRaisesRegex(ValueError,"duplicate"):
            parse_notices([notice(),notice(notice_id="different")],{"Delhi"})
        with self.assertRaisesRegex(ValueError,"city"):
            parse_notices([notice(city="Unknown")],{"Delhi"})

    def test_notice_invalid_timestamps_and_extra_multiplier(self):
        for changes in [{"first_seen_at":"2026-09-18T00:00:00Z"},
                        {"first_seen_at":"2026-09-20T00:00:00"},
                        {"source_url":"file:///tmp/notice"},
                        {"demand_multiplier":2}]:
            with self.assertRaises(ValueError):
                Notice.model_validate(notice(**changes))

    def test_preview_bounded_and_screened_out_visible(self):
        snap=self.snap([row(),row(row_id="other",rank="",qualified="False")],[event()],
                       settings=ScoutSettings(preview_rows=1))
        self.assertEqual(snap.events[0].affected_rows,2)
        self.assertEqual(snap.events[0].qualified_rows,1)
        self.assertEqual(len(snap.events[0].preview),1)
