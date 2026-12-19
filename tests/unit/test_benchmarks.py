"""Tiny authored CSV fixtures, NOT observations from public datasets."""

from pathlib import Path
import tempfile
import unittest

from procure_iq.data.sources.flights import read_flight_quotes
from procure_iq.data.sources.hotel_bookings import read_hotel_bookings
from procure_iq.data.sources.priors import calibrate, effective_settings
from procure_iq.data.simulator.settings import load_simulator_settings

ROOT = Path(__file__).resolve().parents[2]


class BenchmarkAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.hotel = self.path / "hotel.csv"
        self.hotel.write_text(
            "LeadTime,ArrivalDateYear,ArrivalDateMonth,ArrivalDateDayOfMonth,IsCanceled,"
            "ADR,DistributionChannel\n30,2020,January,12,1,100,TA/TO\n"
            "7,2020,January,12,0,105,Direct\n", encoding="utf-8"
        )
        self.flight = self.path / "flight.csv"
        self.flight.write_text(
            "airline,source_city,destination_city,class,departure_time,days_left,price\n"
            "Example,Delhi,Mumbai,Economy,Morning,1,150\n"
            "Example,Delhi,Mumbai,Economy,Morning,35,100\n", encoding="utf-8"
        )

    def test_hotel_source_fields(self):
        rows = list(read_hotel_bookings(self.hotel))
        self.assertEqual(rows[0].lead_days, 30)
        self.assertTrue(rows[0].cancelled)
        self.assertFalse(rows[1].cancelled)

    def test_flight_quote_is_not_booking(self):
        rows = list(read_flight_quotes(self.flight))
        self.assertEqual(rows[0].days_left, 1)
        self.assertNotIn("booking_ts", rows[0].model_dump())

    def test_source_license_attestation(self):
        settings = load_simulator_settings(ROOT / "configs/simulator.yaml")
        with self.assertRaises(ValueError):
            calibrate(settings, hotel=self.hotel, license_reviewed=False)

    def test_calibration_shapes_and_source_hashes(self):
        settings = load_simulator_settings(ROOT / "configs/simulator.yaml")
        summary = calibrate(settings, self.hotel, self.flight, license_reviewed=True)
        self.assertEqual(summary.hotel_rows, 2)
        self.assertAlmostEqual(sum(summary.hotel_lead_weights), 1.0)
        self.assertEqual(summary.hotel_cancellation_rate, 0.5)
        self.assertEqual(summary.flight_economy_near_far_ratio, 1.5)
        self.assertEqual(len(summary.hotel_sha256), 64)
        self.assertNotEqual(effective_settings(settings, summary).flight_lead_gain,
                            settings.flight_lead_gain)

    def test_malformed_source_fails_with_context(self):
        self.hotel.write_text("lead_time,is_canceled\n1,2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hotel CSV row 2"):
            list(read_hotel_bookings(self.hotel))
