"""Data-foundation tests independent of legacy runtime dependencies."""
import importlib.util
import shutil
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("market_calendar", ROOT/"scripts/market_calendar.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)
DATA = ROOT/"datasets/india_market_calendar/v1"


class MarketCalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = mc.verify(DATA)
        cls.events = mc.read_csv(DATA/"event_calendar.csv")
        cls.season = mc.read_csv(DATA/"city_month_seasonality.csv")
        cls.airports = mc.read_csv(DATA/"airport_monthly_observations.csv")
        cls.routes = mc.read_csv(DATA/"route_monthly_observations.csv")
        cls.route_season = mc.read_csv(DATA/"route_month_seasonality.csv")

    def test_exact_city_month_coverage(self):
        expected = {"Bengaluru","Mumbai","Delhi","Hyderabad","Chennai","Kolkata","Pune",
                    "Goa","Jaipur","Ahmedabad","Kochi","Lucknow","Chandigarh","Indore","Bhubaneswar"}
        self.assertEqual(set(r["city"] for r in self.season), expected)
        self.assertEqual(set(Counter(r["city"] for r in self.season).values()), {12})
        self.assertEqual(len(self.season), 180)
        self.assertTrue(all(r["years_used"]=="2" for r in self.season))

    def test_source_integrity(self):
        sources = {r["source_id"] for r in mc.read_csv(DATA/"sources.csv")}
        for row in self.events:
            self.assertIn(row["source_id"], sources)
            if row["local_relevance_source_id"]:
                self.assertIn(row["local_relevance_source_id"],sources)
            self.assertLessEqual(row["start_date"],row["end_date"])
        self.assertEqual(len({r["event_id"] for r in self.events}),len(self.events))

    def test_not_fabricated_commercial_demand(self):
        self.assertTrue(all(r["demand_impact"]=="unknown" for r in self.events))
        self.assertTrue(all(not r["tourism_visits"] and not r["hotel_room_demand"] for r in self.season))
        self.assertFalse(self.manifest["commercial_forecast_validated"])

    def test_verified_schedule(self):
        rows = [r for r in self.events if r["event_key"]=="ahm_kite" and r["start_date"].startswith("2027")]
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["start_date"],rows[0]["end_date"],rows[0]["date_status"]),
                         ("2027-01-10","2027-01-15","published_schedule"))

    def test_recurring_windows_not_confirmed(self):
        rows = [r for r in self.events if r["event_key"]=="durga_puja" and r["start_date"].startswith("2028")]
        self.assertEqual(rows[0]["precision"],"month_window")
        self.assertEqual(rows[0]["date_status"],"recurring_window")

    def test_point_in_time_no_leakage(self):
        result=mc.preview(DATA,date(2026,9,21),"yearly",limit=1)
        self.assertEqual(result["events_total"],0)
        self.assertEqual(result["seasonality_rows"],0)
        self.assertEqual(result["route_seasonality_rows"],0)

    def test_monthly_ahmedabad(self):
        result=mc.preview(DATA,date(2026,12,20),"monthly","Ahmedabad",20)
        self.assertTrue(any(r["event_key"]=="ahm_kite" for r in result["events"]))
        self.assertEqual(result["seasonality_rows"],2)
        self.assertFalse(result["forecast_generated"])
        self.assertFalse(result["execution_authorized"])

    def test_window_notice_vs_date_notice(self):
        result=mc.preview(DATA,date(2027,3,1),"monthly","Bengaluru",20)
        karaga=next(r for r in result["events"] if r["event_key"]=="karaga")
        self.assertEqual(karaga["notice_kind"],"verify_schedule")

    def test_calendar_horizons(self):
        self.assertEqual(mc.horizon_end(date(2026,12,20),"weekly"),date(2026,12,27))
        self.assertEqual(mc.horizon_end(date(2027,1,31),"monthly"),date(2027,2,28))
        self.assertEqual(mc.horizon_end(date(2026,12,20),"quarterly"),date(2027,3,20))
        self.assertEqual(mc.horizon_end(date(2028,2,29),"yearly"),date(2029,2,28))

    def test_observed_counts_and_status(self):
        for r in self.airports:
            self.assertEqual(int(r["passenger_movements"]),int(r["arrivals"])+int(r["departures"]))
        self.assertTrue(all(r["reporting_status"]=="incomplete" for r in self.airports if r["period"]=="2026-11"))
        self.assertTrue(all(r["reporting_status"]=="incomplete" for r in self.routes if r["period"]=="2026-11"))
        self.assertEqual(len(self.routes),len({(r["period"],r["origin_iata"],r["destination_iata"]) for r in self.routes}))

    def test_stable_airport_index(self):
        mumbai=next(r for r in self.season if r["city"]=="Mumbai")
        goa=next(r for r in self.season if r["city"]=="Goa")
        self.assertEqual(mumbai["index_airports"],"BOM")
        self.assertEqual(goa["index_airports"],"GOI;GOX")
        groups=Counter((r["origin_iata"],r["destination_iata"]) for r in self.route_season)
        self.assertEqual(set(groups.values()),{12})

    def test_hash_verification_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"calendar"
            shutil.copytree(DATA,p)
            with (p/"cities.csv").open("a") as f:
                f.write("tampered\n")
            with self.assertRaisesRegex(ValueError,"cities.csv"):
                mc.verify(p)
            mc.build(p)
            self.assertEqual(mc.verify(p),self.manifest)


if __name__ == "__main__":
    unittest.main()
