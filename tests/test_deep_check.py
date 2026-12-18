"""deep_check must never call a business website-less unless that was confirmed."""
import unittest
from unittest.mock import patch

from scanner import scanner as S

LEAD = {"id": 1, "name": "Top Gun Plumbing LLC", "phone": "(713) 555-0100",
        "address": "", "city": "houston", "status": "site_generated", "website_status": "none"}


def place(name="Top Gun Plumbing", phone="", site="", addr="1 Main St, Houston, TX 77002, USA",
          status="OPERATIONAL"):
    return {"displayName": {"text": name}, "nationalPhoneNumber": phone, "websiteUri": site,
            "formattedAddress": addr, "businessStatus": status}


def run(places, pages=None, live="live", raises=None):
    pages = pages or {}

    def dns(host, port):
        if not any(host in u for u in pages):
            raise OSError("no such host")

    with patch.object(S, "_places_top5", side_effect=raises, return_value=places), \
         patch.object(S, "url_liveness", return_value=live), \
         patch.object(S.socket, "getaddrinfo", side_effect=dns), \
         patch.object(S, "_fetch_page", side_effect=lambda u: pages.get(u, (None, "http 404"))):
        return S.deep_check(dict(LEAD))


class DeepCheckTest(unittest.TestCase):
    def test_phone_match_with_live_site_is_has_site(self):
        r = run([place("Other Name"), place("TG Plumbing", "713-555-0100", "https://tg.example")])
        self.assertEqual((r["verdict"], r["url"]), ("has_site", "https://tg.example"))

    def test_permanently_closed(self):
        r = run([place(phone="7135550100", status="CLOSED_PERMANENTLY")])
        self.assertEqual(r["verdict"], "closed")

    def test_same_name_in_another_state_is_not_a_match(self):
        r = run([place(addr="9 Elm St, Tulsa, OK 74101, USA")])
        self.assertEqual(r["verdict"], "unknown")

    def test_matched_listing_without_site_and_no_domain_is_none(self):
        self.assertEqual(run([place(phone="7135550100")])["verdict"], "none")

    def test_own_domain_with_their_phone_beats_googles_silence(self):
        pages = {"https://topgunplumbing.com": ("https://topgunplumbing.com", "<p>Call 713.555.0100</p>")}
        r = run([place(phone="7135550100")], pages)
        self.assertEqual((r["verdict"], r["url"]), ("has_site", "https://topgunplumbing.com"))

    def test_parked_domain_is_not_a_site(self):
        pages = {"https://topgunplumbing.com": ("https://topgunplumbing.com",
                                                "This domain is for sale 713-555-0100")}
        self.assertEqual(run([place(phone="7135550100")], pages)["verdict"], "none")

    def test_google_unavailable_learns_nothing(self):
        r = run([], raises=RuntimeError("quota"))
        self.assertEqual(r["verdict"], "unchecked")
        with patch.object(S, "deep_check", return_value=r):
            self.assertEqual(S.check_website("x", "y")[0], "unknown")


class LongNameTest(unittest.TestCase):
    def test_check_domains_survives_name_too_long_for_dns(self):
        # 2026-12-18 live run: a long business name raised UnicodeError
        # ("label empty or too long") and killed the whole daily scan.
        lead = {"name": "Anthony Shane The Wolf Real Estate Group Luxury Homes Investment Advisors Intl",
                "city": "houston", "phone": "7135550100"}
        self.assertIn(S.check_domains(lead)["verdict"], ("", "unknown", "has_site"))


if __name__ == "__main__":
    unittest.main()
