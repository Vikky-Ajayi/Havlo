"""The homes for sale around a property from the licensed PropertyData API,
used when the live Rightmove search comes back empty (Dec 2026)."""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

from app.services import property_data as pd
from app.services import report_analysis as ra
from app.services import report_writer as rw

PRICES = {"status": "success", "postcode": "NN15AB", "data": {
    "average": 228000, "radius": "0.62", "points_analysed": 3,
    "raw_data": [{"price": 225000, "bedrooms": 2, "distance": "0.11", "lat": 52.2, "lng": -0.88},
                 {"price": "£239,950", "bedrooms": 2, "distance": 0.3},
                 {"price": 210000, "distance": 0.4, "type": "terraced_house"},
                 {"price": None}, "not a listing"]}}
DEMAND = {"status": "success", "data": {"total_for_sale": 412, "total_sstc": 198, "sstc_percentage": 32.5,
                                        "demand_rating": "Balanced market"}}


class ReadingTests(unittest.TestCase):
    def test_listings_become_nearby_rows(self):
        rows, radius = pd.listing_rows(PRICES, bedrooms=2, type_word="Terraced")
        self.assertEqual(radius, 0.62)
        self.assertEqual([r["price"] for r in rows], [225000, 239950, 210000])
        self.assertTrue(all(r["status"] == "on_market" and r["source"] == "propertydata" for r in rows))
        self.assertEqual(rows[0]["type"], "Terraced")
        self.assertEqual(rows[2]["type"], "Terraced")  # their type in the words broad_type knows
        self.assertEqual(rows[2]["bedrooms"], 2)  # filtered by bedrooms, so the subject's
        self.assertEqual(rows[0]["distance"], 0.11)

    def test_unreadable_answers_are_no_data(self):
        self.assertEqual(pd.listing_rows({"status": "success", "data": {"raw_data": [[52.1, -0.8, 225000]]}},
                                         bedrooms=2, type_word=""), ([], None))
        self.assertEqual(pd.listing_rows(None, bedrooms=2, type_word=""), ([], None))
        self.assertIsNone(pd.district_counts({"status": "success", "data": {}}))

    def test_district_counts(self):
        self.assertEqual(pd.district_counts(DEMAND), {"for_sale": 412, "sstc": 198, "sstc_pct": 32.5,
                                                       "rating": "Balanced market"})

    def test_types(self):
        self.assertEqual(pd.api_type("Terraced"), "terraced_house")
        self.assertEqual(pd.api_type("End of Terrace"), "terraced_house")
        self.assertEqual(pd.api_type("Semi-Detached"), "semi-detached_house")
        self.assertEqual(pd.api_type("Detached"), "detached_house")
        self.assertEqual(pd.api_type("Apartment"), "flat")
        self.assertIsNone(pd.api_type(""))


class CallTests(unittest.TestCase):
    def run_it(self, answers, key="k"):
        calls = []

        async def fake_get(_client, endpoint, params):
            calls.append((endpoint, dict(params)))
            return answers.pop(0) if answers else None

        settings = SimpleNamespace(PROPERTYDATA_API_KEY=key)
        with mock.patch.object(pd, "get_settings", return_value=settings), mock.patch.object(pd, "_get", fake_get):
            out = asyncio.run(pd.nearby_for_sale("NN1 5AB", "NN1", bedrooms=2, property_type="Terraced"))
        return out, calls

    def test_similar_homes_and_the_district(self):
        out, calls = self.run_it([PRICES, DEMAND])
        self.assertEqual(calls[0], ("prices", {"postcode": "NN15AB", "points": pd.POINTS, "bedrooms": 2,
                                               "type": "terraced_house"}))
        self.assertEqual(calls[1], ("demand", {"postcode": "NN1"}))
        self.assertEqual(len(out["rows"]), 3)
        self.assertEqual(out["district"]["for_sale"], 412)
        self.assertEqual(out["district_label"], "NN1")

    def test_too_few_of_the_type_asks_for_any_type(self):
        out, calls = self.run_it([None, PRICES, DEMAND])
        self.assertNotIn("type", calls[1][1])
        self.assertEqual(len(out["rows"]), 3)

    def test_no_key_no_calls(self):
        out, calls = self.run_it([PRICES, DEMAND], key="")
        self.assertIsNone(out)
        self.assertEqual(calls, [])


class ReportTests(unittest.TestCase):
    INTEL = {"area_label": "within 0.62 miles", "basis_label": "similar homes (same type, a bedroom either way)",
             "sources": {"nearby": "propertydata", "district": {"for_sale": 412, "sstc": 198, "label": "NN1"}},
             "market": {"for_sale": 3, "alternatives": 3, "new_30": [], "competing": [{"price": 225000, "bedrooms": 2}]},
             "vendor_view": {"agreed_since_listed": 0, "reduced_nearby": 0, "sold_since_listed": 3},
             "headline": {"dom_benchmark": None}, "pricing": {"median_for_sale": 225000, "premium_pct": 3.1},
             "sold": {"count_12m": 56}}

    def test_licensed_data_counts_as_searched_and_leaves_out_what_it_lacks(self):
        m = ra.market_facts(self.INTEL)
        self.assertTrue(m["live_listings_searched"])
        self.assertEqual(m["homes_for_sale_now"], 3)
        self.assertEqual(m["within_15pct_of_your_price"], 3)
        self.assertEqual(m["median_asking_for_sale"], 225000)
        for k in ("new_listings_last_30_days", "reduced_nearby", "agreed_since_you_listed"):
            self.assertIsNone(m[k], k)  # not in the licensed data: not reported as none
        self.assertEqual(m["district_for_sale"], 412)
        self.assertIn("NN1", m["district_covers"])

    def test_competition_is_judged_and_shown(self):
        facts = rw.factor_facts(ra.analyse({"address": "x"}, asking_price=232_000, intel=self.INTEL))
        self.assertFalse(facts["active_competition"]["data_limited"])
        self.assertIsNone(facts["active_competition"]["verdict"])  # 3 within 15%: the model judges it
        table = rw.competition_table(self.INTEL)
        self.assertEqual(table["for_sale_now"], 3)


if __name__ == "__main__":
    unittest.main()
