"""Offline regression checks for the localized dashboard map."""
import csv
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src/procure_iq/ui/static"


def contains(ring, lon, lat):
    """Ray-cast a geographic point against a closed GeoJSON exterior ring."""
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (x2 - x1) * (lat - y1) / (y2 - y1):
                inside = not inside
    return inside


class IndiaBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = (STATIC / "india-boundary.js").read_text(encoding="utf-8")
        cls.rings = json.loads(data.split("const INDIA_BOUNDARY = ", 1)[1].strip().rstrip(";"))

    def assert_on_land(self, lon, lat):
        self.assertTrue(any(contains(ring, lon, lat) for ring in self.rings), (lon, lat))

    def test_localized_north_and_islands(self):
        self.assertEqual(len(self.rings), 35)
        # India-viewpoint geometry deliberately includes the claimed northern extent.
        for name, lon, lat in [
            ("Srinagar", 74.7973, 34.0837),
            ("Leh", 77.5771, 34.1526),
            ("Gilgit (claimed extent)", 74.3081, 35.9187),
            ("Muzaffarabad (claimed extent)", 73.4711, 34.3551),
            ("Aksai Chin (claimed extent)", 79.8, 35.2),
            ("Port Blair", 92.74, 11.67),
            ("Kavaratti", 72.64, 10.565),
        ]:
            with self.subTest(location=name):
                self.assert_on_land(lon, lat)
        self.assertGreater(max(lat for ring in self.rings for _, lat in ring), 37)
        self.assertLess(min(lat for ring in self.rings for _, lat in ring), 7)

    def test_existing_market_markers_remain_on_land(self):
        with (ROOT / "datasets/india_market_calendar/v1/cities.csv").open(
            encoding="utf-8", newline=""
        ) as source:
            cities = list(csv.DictReader(source))
        self.assertEqual(len(cities), 15)
        for row in cities:
            with self.subTest(city=row["city"]):
                self.assert_on_land(float(row["longitude"]), float(row["latitude"]))

    def test_closed_rings_fit_the_existing_svg_projection(self):
        js = (STATIC / "manager.js").read_text(encoding="utf-8")
        html = (STATIC / "manager.html").read_text(encoding="utf-8")
        # Outline and route/marker coordinates use this same projection.
        m = re.search(
            r"function mapPoint\(lon,lat\)\{return \[(\d+)\+\(lon-(\d+)\)\*([\d.]+),(\d+)\+\(([\d.]+)-lat\)\*([\d.]+)\]\}",
            js,
        )
        self.assertIsNotNone(m)
        x0, lon0, xs, y0, lat0, ys = map(float, m.groups())
        view = re.search(r'id="india-map" viewBox="0 0 (\d+) (\d+)"', html)
        self.assertIsNotNone(view)
        width, height = map(int, view.groups())
        self.assertIn("India-viewpoint outline (claimed extent; illustrative only)", html)
        for ring in self.rings:
            self.assertGreaterEqual(len(ring), 4)
            self.assertEqual(ring[0], ring[-1])
            for lon, lat in ring:
                self.assertTrue(0 < x0 + (lon - lon0) * xs < width)
                self.assertTrue(0 < y0 + (lat0 - lat) * ys < height)
