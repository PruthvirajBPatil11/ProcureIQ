from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import unittest

from procure_iq.data.contracts import InventoryItem, MarketEvent, MarketObservation
from procure_iq.features.build import build_feature, build_label
from procure_iq.features.calendar import calendar_features
from procure_iq.features.contracts import MODEL_COLUMNS, METADATA_COLUMNS, TARGET_COLUMNS
from procure_iq.features.events import event_features
from procure_iq.features.history import CompletedHistory
from procure_iq.features.pace import pace_features
from procure_iq.features.settings import load_feature_settings
from procure_iq.features.splits import SplitBoundaries

ROOT = Path(__file__).resolve().parents[2]
UTC = timezone.utc
STAY = date(2026, 12, 10)


def observation(stay=STAY, lead=14, starting=10, bookings=5, cancellations=1,
                searches=20, price="120", events=""):
    confirmed = starting + bookings - cancellations
    return MarketObservation(
        product_id="hotel-1", product_type="hotel", city="Bengaluru",
        stay_date=stay, observed_at=datetime.combine(
            stay-timedelta(days=lead), datetime.min.time(), UTC),
        lead_days=lead, capacity=30, starting_confirmed=starting, cancellations=cancellations,
        bookings=bookings, confirmed=confirmed, searches=searches,
        market_price=Decimal(price), supplier_price=Decimal(price) * Decimal("0.75"),
        sold_out_flag=confirmed == 30, known_event_ids=events, currency="USD",
    )


def complete(stay, final_units=20):
    first = observation(stay, lead=30, starting=0, bookings=10, cancellations=0)
    last = observation(stay, lead=0, starting=10, bookings=final_units-10, cancellations=0)
    return (first, last)


class PointInTimeTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_feature_settings(ROOT / "configs/features.yaml")
        self.item = InventoryItem(
            product_id="hotel-1", product_type="hotel", city="Bengaluru",
            supplier="synthetic", capacity=30, base_price=Decimal("100"),
            currency="USD", rate_plan="BB",
        )
        self.first = observation(lead=30, starting=0, bookings=10, cancellations=0, searches=30)
        self.current = observation()
        self.prefix = (self.first, self.current)

    def feature(self, history=None, events=()):
        return build_feature(
            self.item, self.prefix, history or CompletedHistory(), events,
            5.0, self.settings, "test",
        )

    def test_calendar_cyclical_bounds(self):
        features = calendar_features(date(2024,2,29))
        self.assertEqual(features["service_month"],2)
        self.assertLessEqual(abs(features["service_doy_sin"]),1)
        self.assertLessEqual(abs(features["service_doy_cos"]),1)

    def test_golden_pace_and_scarcity(self):
        row = self.feature()
        self.assertEqual(row.cumulative_bookings,15)
        self.assertEqual(row.cumulative_cancellations,1)
        self.assertEqual(row.confirmed,14)
        self.assertEqual(row.remaining_capacity,16)
        self.assertEqual(row.days_since_previous,16)
        self.assertAlmostEqual(row.occupancy,14/30)
        self.assertAlmostEqual(row.look_to_book_ratio,4.0)
        self.assertAlmostEqual(row.booking_conversion_rate,0.25)
        self.assertAlmostEqual(row.quote_relative_base,1.2)
        self.assertAlmostEqual(row.search_relative_change,-1/3)

    def test_first_observation_does_not_guess_interval(self):
        pace = pace_features([self.first])
        self.assertIsNone(pace["booking_rate_per_day"])
        self.assertIsNone(pace["search_relative_change"])

    def test_label_arithmetic_and_suffix_changes_do_not_change_features(self):
        before = self.feature()
        final1 = observation(lead=0, starting=14, bookings=6, cancellations=2,price="180")
        final2 = observation(lead=0, starting=14, bookings=12,cancellations=0,price="200")
        label1 = build_label(self.current,[final1],"test")
        label2 = build_label(self.current,[final2],"test")
        self.assertEqual(label1.remaining_net_confirmed,4)
        self.assertAlmostEqual(label1.future_cancellation_share,2/20)
        self.assertEqual(label2.remaining_net_confirmed,12)
        self.assertNotEqual(label1.final_market_quote,label2.final_market_quote)
        self.assertEqual(before,self.feature())
        self.assertFalse(set(MODEL_COLUMNS) & set(TARGET_COLUMNS))

    def test_future_completed_service_cannot_change_earlier_features(self):
        history = CompletedHistory()
        cutoff = self.current.observed_at.date()
        history.append_completed(complete(cutoff-timedelta(days=1)))
        before = self.feature(history)
        # A service date already observed in file order, but finalizes after feature cutoff.
        history.append_completed(complete(cutoff+timedelta(days=1),29))
        after = self.feature(history)
        self.assertEqual(before,after)
        self.assertEqual(after.trailing_short_count,1)

    def test_exact_same_timestamp_completion_excluded(self):
        history = CompletedHistory()
        history.append_completed(complete(self.current.observed_at.date()))
        self.assertEqual(self.feature(history).trailing_short_count,0)

    def test_prior_year_join_if_complete(self):
        history = CompletedHistory()
        old = STAY-timedelta(days=self.settings.comparison_lag_days)
        old_first = observation(old,lead=30,starting=0,bookings=10,cancellations=0)
        old_lead = observation(old,lead=14,starting=10,bookings=5,cancellations=0)
        final = observation(old,lead=0,starting=15,bookings=5,cancellations=0)
        history.append_completed((old_first,old_lead,final))
        row = self.feature(history)
        self.assertTrue(row.comparison_available)
        self.assertEqual(row.prior_year_same_lead_confirmed,15)
        self.assertEqual(row.prior_year_remaining_net,5)
        self.assertAlmostEqual(row.pace_vs_prior_year_ratio,14/15)

    def test_missing_history_not_zero_imputed(self):
        row = self.feature()
        self.assertFalse(row.comparison_available)
        self.assertIsNone(row.prior_year_remaining_net)
        self.assertIsNone(row.trailing_short_mean_final_quote)

    def test_event_not_visible_before_announcement(self):
        event = MarketEvent(
            event_id="e",city="Bengaluru",kind="weather_disruption",starts=STAY,ends=STAY,
            known_at=self.current.observed_at+timedelta(days=1),
            demand_multiplier=0.35,price_multiplier=0.9,
        )
        result = event_features(self.current,(event,),5)
        self.assertEqual(result["known_event_count"],0)
        self.assertEqual(result["announced_demand_multiplier"],1.0)
        self.assertFalse(result["event_confidence_available"])
        leaked = observation(events="e")
        with self.assertRaisesRegex(ValueError,"visibility mismatch"):
            event_features(leaked,(event,),5)

    def test_event_effect_at_exact_announcement(self):
        current = observation(events="e")
        event = MarketEvent(
            event_id="e",city="Bengaluru",kind="weather_disruption",starts=STAY,ends=STAY,
            known_at=current.observed_at,demand_multiplier=0.35,price_multiplier=0.9,
        )
        result = event_features(current,(event,),5)
        self.assertEqual(result["known_event_count"],1)
        self.assertAlmostEqual(result["modeled_weather_severity"],0.65)
        self.assertEqual(result["announced_price_multiplier"],0.9)

    def test_split_purges_labels_crossing_boundaries(self):
        end = datetime(2026,12,19,tzinfo=UTC)
        b = SplitBoundaries.from_end(end,90,90)
        self.assertEqual(b.assign(b.validation_start-timedelta(days=2),
                                  b.validation_start-timedelta(days=1)),"train")
        self.assertEqual(b.assign(b.validation_start-timedelta(days=2),
                                  b.validation_start),"purged")
        self.assertEqual(b.assign(b.test_start-timedelta(days=1),b.test_start),"purged")
        self.assertEqual(b.assign(b.test_start,b.test_start+timedelta(days=1)),"test")
        with self.assertRaises(ValueError):
            b.assign(b.test_start,end)

    def test_metadata_never_model_inputs(self):
        self.assertFalse(set(MODEL_COLUMNS) & set(METADATA_COLUMNS))
        self.assertNotIn("requested_units",MODEL_COLUMNS)
        self.assertNotIn("rejected_units",MODEL_COLUMNS)
