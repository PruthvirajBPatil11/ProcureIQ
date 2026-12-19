from datetime import date, datetime, timezone
from decimal import Decimal
import unittest

from pydantic import ValidationError

from procure_iq.core.domain import Opportunity, Playbook, Position, Product


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.hotel = Product(
            product_id="hotel-1", product_type="hotel", city="Bengaluru",
            supplier="supplier-1", service_date=date(2027, 1, 1), rate_plan="BB",
        )
        self.opportunity = {
            "opportunity_id": "opp-1", "product": self.hotel, "mode": "pre_buy",
            "unit_cost": "100", "currency": "USD", "min_lot": 10, "max_units": 20,
            "buy_by": date(2026, 12, 30),
        }

    def test_hotel_rate_plan_required(self):
        with self.assertRaises(ValidationError):
            Product.model_validate(self.hotel.model_dump() | {"rate_plan": None})

    def test_flight_departure_timezone_required(self):
        data = self.hotel.model_dump() | {
            "product_type": "flight", "route": "BLR-DEL", "departure_at": datetime(2027, 1, 1),
        }
        with self.assertRaises(ValidationError):
            Product.model_validate(data)
        flight = Product.model_validate(data | {
            "departure_at": datetime(2027, 1, 1, tzinfo=timezone.utc),
        })
        self.assertEqual(flight.route, "BLR-DEL")

    def test_money_decimal(self):
        opp = Opportunity.model_validate(self.opportunity)
        self.assertIsInstance(opp.unit_cost, Decimal)
        self.assertEqual(opp.unit_cost, Decimal("100"))

    def test_invalid_lot_rejected(self):
        with self.assertRaises(ValidationError):
            Opportunity.model_validate(self.opportunity | {"min_lot": 21})

    def test_invalid_buy_date_rejected(self):
        with self.assertRaises(ValidationError):
            Opportunity.model_validate(self.opportunity | {"buy_by": date(2027, 1, 2)})

    def test_invalid_salvage_rejected(self):
        with self.assertRaises(ValidationError):
            Opportunity.model_validate(self.opportunity | {"salvage_per_unit": "101"})

    def test_budget_reconciliation(self):
        position = Position(opportunity_id="opp-1", units=10, committed_capital="1000")
        data = dict(
            budget="2000", currency="USD", positions=(position,), capital_used="1000",
            expected_profit="150", stop_loss="200", config_hash="a" * 64,
        )
        self.assertEqual(Playbook(**data).capital_used, Decimal("1000"))
        with self.assertRaises(ValidationError):
            Playbook(**(data | {"capital_used": "999"}))
        with self.assertRaises(ValidationError):
            Playbook(**(data | {"budget": "500"}))
        with self.assertRaises(ValidationError):
            Playbook(**(data | {"positions": (position, position), "capital_used": "2000"}))
