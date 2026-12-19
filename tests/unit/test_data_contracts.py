"""Validate synthetic data contracts and reject unexpected or inconsistent data."""

from datetime import date, datetime, timezone
from decimal import Decimal
import unittest

from pydantic import ValidationError

from procure_iq.data.contracts import BookingRecord, MarketObservation, OracleOutcome


class DataContractTests(unittest.TestCase):
    def setUp(self):
        self.stay = date(2026, 12, 17)
        self.when = datetime(2026, 12, 10, tzinfo=timezone.utc)
        self.market = dict(
            product_id="p", product_type="hotel", city="Bengaluru", stay_date=self.stay,
            observed_at=self.when, lead_days=7, capacity=10, starting_confirmed=5,
            cancellations=2, bookings=7, confirmed=10, searches=14, market_price="100",
            supplier_price="75", sold_out_flag=True, currency="USD",
        )

    def test_observation_reconciliation(self):
        record = MarketObservation(**self.market)
        self.assertEqual(record.market_price, Decimal("100"))
        self.assertNotIn("requested_units", record.model_dump())
        with self.assertRaises(ValidationError):
            MarketObservation(**(self.market | {"confirmed": 11}))
        with self.assertRaises(ValidationError):
            MarketObservation(**(self.market | {"sold_out_flag": False}))
        with self.assertRaises(ValidationError):
            MarketObservation(**(self.market | {"requested_units": 50}))

    def test_booking_requires_correct_lead_and_agent(self):
        booking = dict(
            record_id="b", product_id="p", product_type="hotel", city="Bengaluru",
            supplier="s", stay_date=self.stay, booking_ts=self.when, lead_days=7,
            units=1, price="100", cancelled=False, sold_out_flag=False, channel="agent",
            agent_id="agency", currency="USD",
        )
        self.assertEqual(BookingRecord(**booking).lead_days, 7)
        with self.assertRaises(ValidationError):
            BookingRecord(**(booking | {"lead_days": 6}))
        with self.assertRaises(ValidationError):
            BookingRecord(**(booking | {"agent_id": None}))

    def test_oracle_reconciliation(self):
        with self.assertRaises(ValidationError):
            OracleOutcome(
                product_id="p", stay_date=self.stay, observed_at=self.when,
                requested_units=10, accepted_units=9, rejected_units=2,
            )
