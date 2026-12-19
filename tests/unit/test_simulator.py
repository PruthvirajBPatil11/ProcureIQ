from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import unittest

from numpy.random import default_rng
from pydantic import ValidationError

from procure_iq.core.config import load_config
from procure_iq.data.contracts import InventoryItem, MarketEvent
from procure_iq.data.simulator.cancellations import cancel_units
from procure_iq.data.simulator.events import visible_event_effects
from procure_iq.data.simulator.pricing import price_at
from procure_iq.data.simulator.settings import SimulatorSettings, load_simulator_settings
from procure_iq.data.simulator.world import catalog, checkpoints, history_start

ROOT = Path(__file__).resolve().parents[2]


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "configs/default.yaml")
        self.settings = load_simulator_settings(ROOT / "configs/simulator.yaml")

    def test_catalog_granularity(self):
        items = catalog(self.config, self.settings)
        self.assertEqual(len(items), 126)
        self.assertEqual(len({i.product_id for i in items}), len(items))
        self.assertEqual(len({i.city for i in items if i.product_type == "hotel"}), 15)
        routes = {}
        for item in items:
            if item.product_type == "flight":
                routes.setdefault(item.route, set()).add(item.departure_hour)
        self.assertEqual(len(routes), 12)
        self.assertTrue(all(len(hours) == 3 for hours in routes.values()))

    def test_calendar_months(self):
        self.assertEqual(history_start(date(2024, 2, 29), 12), date(2023, 2, 28))

    def test_invalid_lead_weights(self):
        raw = self.settings.model_dump()
        raw["lead_weights"] = (0.5,) * len(self.settings.lead_days)
        with self.assertRaises(ValidationError):
            SimulatorSettings.model_validate(raw)

    def test_cancellations_bounded_by_inventory(self):
        agent, direct = cancel_units(10, 5, default_rng(42), self.settings)
        self.assertTrue(0 <= agent <= 10 and 0 <= direct <= 5)

    def test_event_announcement_no_future_leakage(self):
        event = MarketEvent(
            event_id="e", city="Bengaluru", kind="weather_disruption",
            starts=date(2026, 12, 17), ends=date(2026, 12, 18),
            known_at=datetime(2026, 12, 15, tzinfo=timezone.utc),
            demand_multiplier=0.35, price_multiplier=0.9,
        )
        unseen = visible_event_effects(
            (event,), "Bengaluru", event.starts, datetime(2026, 12, 14, tzinfo=timezone.utc), 5
        )
        known = visible_event_effects(
            (event,), "Bengaluru", event.starts, event.known_at, 5
        )
        self.assertEqual(unseen, (1.0, 1.0, ""))
        self.assertEqual(known, (0.35, 0.9, "e"))

    def test_flight_lead_time_golden(self):
        item = InventoryItem(
            product_id="f", product_type="flight", city="Delhi", supplier="a", capacity=100,
            base_price=Decimal(100), currency="USD", route="BLR-DEL", departure_hour=7,
        )
        p5, _ = price_at(item, 5, 0, 1.0, self.settings)
        p0, _ = price_at(item, 0, 0, 1.0, self.settings)
        self.assertAlmostEqual(float(p5 / 100), 1.40, places=2)
        self.assertEqual(p0, Decimal("166.00"))

    def test_seed_reproducibility(self):
        def snapshot():
            return next(checkpoints(self.config, self.settings, limit_days=1))
        self.assertEqual(snapshot(), snapshot())

    def test_soldout_censoring_separates_oracle(self):
        sold_out = [cp for cp in checkpoints(self.config, self.settings, limit_days=1)
                    if cp.oracle.rejected_units > 0]
        self.assertTrue(sold_out)
        cp = sold_out[0]
        self.assertTrue(cp.observable.sold_out_flag)
        self.assertEqual(cp.observable.bookings, cp.oracle.accepted_units)
        self.assertNotIn("rejected_units", cp.observable.model_dump())
