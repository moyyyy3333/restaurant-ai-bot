"""Discovery finds Google listings without a real website and stores them as unverified."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import db  # noqa: E402
from scanner import scanner  # noqa: E402


def place(pid, name, phone="(713) 555-0100", website="", status="OPERATIONAL"):
    p = {"id": pid, "displayName": {"text": name}, "formattedAddress": "1 Main St, Houston, TX",
         "nationalPhoneNumber": phone, "businessStatus": status, "rating": 4.5}
    if website:
        p["websiteUri"] = website
    return p


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        # db may already be imported by an earlier test module, so point it at a fresh file here.
        db.TURSO_DATABASE_URL = str(Path(tempfile.mkdtemp()) / "discovery-test.db")
        db.TURSO_AUTH_TOKEN = "test-token"
        db._schema_ready = False
        db.init_db()

    def test_scan_area_keeps_only_callable_unverified_newcomers(self):
        db.ensure_schema()
        listings = [
            place("a", "Corner Barber", "(713) 555-0101"),                       # keep
            place("b", "Facebook Only Salon", "(713) 555-0102", "https://facebook.com/x"),  # keep: social is not a site
            place("c", "Has A Site Barber", "(713) 555-0103", "https://hasasite-barber.com"),  # skip
            place("d", "No Phone Barber", ""),                                   # skip: nobody to call
            place("e", "Shut Down Barber", "(713) 555-0105", status="CLOSED_PERMANENTLY"),  # skip
            place("f", "Starbucks", "(713) 555-0106"),                           # skip: chain
        ]
        with patch.object(scanner, "_places_nearby", return_value=listings), \
             patch.object(scanner, "check_domains", return_value={"verdict": ""}):
            self.assertEqual(scanner.scan_area("Montrose", "houston", "barber"), 2)
            # a second pass finds the same listings: nothing new, no duplicates
            self.assertEqual(scanner.scan_area("Montrose", "houston", "barber"), 0)
        with db.conn() as c:
            rows = {r["name"]: r["website_status"] for r in c.execute("SELECT name, website_status FROM leads")}
        self.assertEqual(rows, {"Corner Barber": "unknown", "Facebook Only Salon": "unknown"})

    def test_own_domain_found_for_free_means_no_lead(self):
        db.ensure_schema()
        with patch.object(scanner, "_places_nearby", return_value=[place("g", "Domain Haver Cafe", "(713) 555-0107")]), \
             patch.object(scanner, "check_domains", return_value={"verdict": "has_site"}):
            self.assertEqual(scanner.scan_area("Montrose", "houston", "cafe"), 0)

    def test_every_google_type_was_accepted_by_google(self):
        probed_ok = {"restaurant", "cafe", "bakery", "barber_shop", "beauty_salon", "car_repair", "gym",
                     "florist", "dentist", "lawyer", "plumber", "electrician", "roofing_contractor",
                     "locksmith", "jewelry_store", "veterinary_care", "laundry", "accounting",
                     "real_estate_agency"}
        self.assertLessEqual(set(scanner.GOOGLE_TYPE.values()), probed_ok)  # a typo here = 400 from Google every day

    def test_daily_sample_skips_categories_google_cannot_search(self):
        calls = []
        with patch.object(scanner, "scan_area", side_effect=lambda a, city, category, max_results: calls.append(category) or 0), \
             patch.object(scanner.time, "sleep"):
            scanner.daily_scan_sample(budget=50, cities=["houston"], categories=["tattoo", "photo", "cafe"])
        self.assertTrue(calls and set(calls) == {"cafe"})


if __name__ == "__main__":
    unittest.main()
