"""Homepage / health must never crash the Vercel function."""
import json
import os
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch

# Point Turso at a throwaway file before importing app modules.
# landing/config must not be imported before this, or they freeze an empty URL
# and tests share /tmp/restaurant-ai-bot.db.
_TMP = Path(tempfile.mkdtemp()) / "test.db"
os.environ["TURSO_DATABASE_URL"] = str(_TMP)
os.environ["TURSO_AUTH_TOKEN"] = "test-token"

import db  # noqa: E402
import config  # noqa: E402
import landing  # noqa: E402
import server  # noqa: E402
from generator import generate_site  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402


class HandlerTests(unittest.TestCase):
    def setUp(self):
        # unittest discovery can import emailer (and therefore db/config) before
        # this module. Select this suite's database explicitly instead of
        # relying on import order.
        db.TURSO_DATABASE_URL = str(_TMP)
        db.TURSO_AUTH_TOKEN = "test-token"
        db._schema_ready = False
        if _TMP.exists():
            _TMP.unlink()

    def _serve(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd

    def _get(self, httpd, path):
        conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=5)
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        headers = {k.lower(): v for k, v in resp.getheaders()}
        conn.close()
        return resp.status, body, headers

    def test_homepage_creates_schema_and_returns_html(self):
        httpd = self._serve()
        try:
            status, body, headers = self._get(httpd, "/")
            self.assertEqual(status, 200)
            self.assertIn("text/html", headers.get("content-type", ""))
            self.assertNotIn("noindex", headers.get("x-robots-tag", ""))
            self.assertIn(b"<!DOCTYPE html>", body)
            self.assertIn("No website? We’ll build".encode(), body)
            self.assertIn(b'class="extra">you </span>one.', body)
            self.assertIn(b"Get ", body)
            self.assertIn(b"free ", body)
            self.assertIn(b"preview", body)
            self.assertIn(landing.SUB.encode(), body)
            self.assertIn(b"For local businesses stuck on Facebook, Instagram", body)
            self.assertIn(b"Local businesses", body)
            self.assertIn(landing.ONE_LINER.encode(), body)
            self.assertIn(b"We find you", body)
            self.assertIn(b"We build a preview", body)
            self.assertIn(b"You approve", body)
            self.assertIn(b'id="how-it-works"', body)
            self.assertIn(landing.EMPTY_SITES.encode(), body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_homepage_uses_long_copy_when_layout_has_room(self):
        httpd = self._serve()
        try:
            _, body, _ = self._get(httpd, "/")
            self.assertIn(b'class="extra">you </span>', body)
            self.assertIn(b".extra { display: none; }", body)
            self.assertIn(b".extra { display: inline; }", body)
            self.assertIn(landing.PRICE_LINE.encode(), body)
            self.assertIn(landing.PRICE_ONE_LINER.encode(), body)
            self.assertIn(b"Claim for $99", body)
            self.assertIn(b'action="/api/claim/checkout"', body)
            self.assertIn(b'name="care" value="none"', body)
            self.assertIn(b'name="care" value="monthly"', body)
            self.assertIn(b'name="care" value="yearly"', body)
            self.assertIn(b"Care $29/mo", body)
            self.assertIn(b"Care $249/yr", body)
            self.assertIn(b"Get free preview", body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_stats_returns_former_homepage_json(self):
        httpd = self._serve()
        try:
            status, body, headers = self._get(httpd, "/stats")
            self.assertEqual(status, 200)
            self.assertIn("application/json", headers.get("content-type", ""))
            data = json.loads(body)
            self.assertTrue(data["ok"])
            self.assertEqual(data["service"], "local-business-ai-bot")
            self.assertEqual(data["leads"], 0)
            self.assertEqual(data["sites"], 0)
            self.assertIn("businesses", data)
            self.assertIn("by_city", data)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_health_always_200(self):
        httpd = self._serve()
        try:
            for path in ("/health", "/api/health"):
                status, body, _ = self._get(httpd, path)
                self.assertEqual(status, 200)
                data = json.loads(body)
                self.assertTrue(data["ok"])
                self.assertIn(data["db"], ("ok", "unconfigured", "error"))
                self.assertNotIn("leads", data)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_render_refuses_localhost_public_links(self):
        with patch.object(config, "DEMO_BASE_URL", "http://localhost:8080"), \
             patch.object(config, "UNSUBSCRIBE_BASE", "https://public.example"):
            with self.assertRaisesRegex(RuntimeError, "DEMO_BASE_URL"):
                config.validate_production_urls({"RENDER": "true"})

    def test_local_development_allows_localhost_links(self):
        with patch.object(config, "DEMO_BASE_URL", "http://localhost:8080"), \
             patch.object(config, "UNSUBSCRIBE_BASE", "http://localhost:8080"):
            config.validate_production_urls({})

    def test_homepage_survives_stats_failure(self):
        httpd = self._serve()
        try:
            with patch.object(db, "get_stats", side_effect=ValueError("no such table: leads")):
                status, body, _ = self._get(httpd, "/")
            self.assertEqual(status, 200)
            self.assertIn(b"<!DOCTYPE html>", body)
            self.assertIn("No website? We’ll build".encode(), body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_stats_survives_stats_failure(self):
        httpd = self._serve()
        try:
            with patch.object(db, "get_stats", side_effect=ValueError("no such table: leads")):
                status, body, _ = self._get(httpd, "/stats")
            self.assertEqual(status, 200)
            data = json.loads(body)
            self.assertTrue(data["ok"])
            self.assertEqual(data.get("error"), "stats_unavailable")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_get_stats_bootstraps_missing_leads_table(self):
        # Production crashed here: GET / -> get_stats -> no such table: leads
        stats = db.get_stats()
        self.assertEqual(stats["leads"], 0)
        self.assertEqual(stats["sites"], 0)

    def test_demo_regenerates_when_file_missing(self):
        db.ensure_schema()
        bid = db.upsert_business(
            google_place_id="test-place-1", name="Taqueria Test",
            address="123 Main St", city="houston", category="restaurant",
            phone="7135550100", rating=4.5)
        lid = db.create_lead(
            bid, name="Taqueria Test", address="123 Main St", city="houston",
            category="restaurant", phone="7135550100", rating=4.5)
        token = "testtoken1"
        db.update_lead(lid, demo_token=token, status="site_generated")
        with db.conn() as c:
            c.execute(
                """INSERT INTO demo_sites
                   (lead_id, business_id, token, html_path, created_at)
                   VALUES (?,?,?,?,?)""",
                (lid, bid, token, "/no/such/path.html", db.now()))
        httpd = self._serve()
        try:
            status, body, headers = self._get(httpd, f"/demo/{token}")
            self.assertEqual(status, 200)
            self.assertIn(b"Taqueria Test", body)
            self.assertIn(b"<!DOCTYPE html>", body)
            self.assertNotIn(b"Sample image", body)
            self.assertNotIn(b"your photos go here", body)
            self.assertEqual(headers.get("x-demo-cache"), "miss")
            self.assertIn("s-maxage=", headers.get("cache-control", ""))
            self.assertIn("stale-while-revalidate", headers.get("cache-control", ""))
            self.assertIn("server-timing", headers)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def _seed_demo(self, name="Taqueria Test", category="restaurant",
                   token="testtoken1", html="<html>OLD GENERIC</html>", expires=None):
        db.ensure_schema()
        bid = db.upsert_business(
            google_place_id=f"test-place-{token}", name=name,
            address="123 Main St", city="houston", category=category,
            phone="7135550100", rating=4.5)
        lid = db.create_lead(
            bid, name=name, address="123 Main St", city="houston",
            category=category, phone="7135550100", rating=4.5)
        db.update_lead(lid, demo_token=token, status="site_generated",
                       demo_expires_at=expires)
        with db.conn() as c:
            c.execute(
                """INSERT INTO demo_sites
                   (lead_id, business_id, token, html_path, html, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (lid, bid, token, "/no/such/path.html", html, db.now()))
        return lid

    def test_demo_rebuilds_stale_stored_html(self):
        self._seed_demo(name="Simply Phở", token="pho-token",
                        html="<html>House Specialty OLD</html>")
        httpd = self._serve()
        try:
            status, body, headers = self._get(httpd, "/demo/pho-token")
            self.assertEqual(status, 200)
            self.assertIn(b"Simply", body)
            self.assertNotIn(b"Sample image", body)
            self.assertNotIn(b"House Specialty OLD", body)
            self.assertIn(b"Ph", body)
            self.assertEqual(headers.get("x-demo-cache"), "miss")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_expired_demo_regenerates_instead_of_410(self):
        self._seed_demo(token="expired-token", expires="2000-01-01T00:00:00")
        httpd = self._serve()
        try:
            status, body, _ = self._get(httpd, "/demo/expired-token")
            self.assertEqual(status, 200)
            self.assertNotEqual(status, 410)
            self.assertIn(b"Taqueria Test", body)
            self.assertIn(b"<!DOCTYPE html>", body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_demo_expires_48h_after_first_real_open_not_before(self):
        from datetime import datetime, timedelta
        lid = self._seed_demo(token="clock-token", html="<html>OLD GENERIC</html>")
        httpd = self._serve()
        try:
            hdr = {"User-Agent": "Mozilla/5.0 (iPhone) Safari"}
            def get(path, ua=hdr["User-Agent"], method="GET"):
                import urllib.request
                req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{path}", headers={"User-Agent": ua},
                                             method=method, data=b"" if method == "POST" else None)
                try:
                    r = urllib.request.urlopen(req, timeout=20); return r.status, r.read()
                except urllib.error.HTTPError as e:
                    return e.code, e.read()
            # bots and the owner (?o=1) do not start the clock or count as views
            self.assertEqual(get("/demo/clock-token", "facebookexternalhit/1.1")[0], 200)
            self.assertEqual(get("/demo/clock-token?o=1")[0], 200)
            with db.conn() as c:
                self.assertIsNone(c.execute("SELECT demo_first_open FROM leads WHERE id=?", (lid,)).fetchone()[0])
                self.assertEqual(c.execute("SELECT views FROM demo_sites WHERE token='clock-token'").fetchone()[0], 0)
            # loading the page is not an open: a link fetched automatically when a text is sent looks like a browser
            status, body = get("/demo/clock-token")
            self.assertEqual(status, 200)
            self.assertIn(b"/demo/clock-token/open", body)             # visitors get the open signal...
            self.assertNotIn(b"/demo/clock-token/open", get("/demo/clock-token?o=1")[1])   # ...the owner does not
            self.assertEqual(get("/demo/clock-token/open", "Twitterbot/1.0", "POST")[0], 204)
            with db.conn() as c:
                self.assertIsNone(c.execute("SELECT demo_first_open FROM leads WHERE id=?", (lid,)).fetchone()[0])
                self.assertEqual(c.execute("SELECT views FROM demo_sites WHERE token='clock-token'").fetchone()[0], 0)
            # a person touching or scrolling the page starts the clock, once
            self.assertEqual(get("/demo/clock-token/open", method="POST")[0], 204)
            with db.conn() as c:
                first = c.execute("SELECT demo_first_open FROM leads WHERE id=?", (lid,)).fetchone()[0]
                self.assertEqual(c.execute("SELECT views FROM demo_sites WHERE token='clock-token'").fetchone()[0], 1)
            self.assertTrue(first)
            self.assertEqual(get("/demo/clock-token/open", method="POST")[0], 204)
            self.assertEqual(get("/demo/no-such-token/open", method="POST")[0], 204)
            with db.conn() as c:
                self.assertEqual(c.execute("SELECT demo_first_open FROM leads WHERE id=?", (lid,)).fetchone()[0], first)
            # 49 hours later: gone for visitors and bots, still open for the owner
            old = (datetime.now() - timedelta(hours=49)).isoformat(timespec="seconds")
            with db.conn() as c:
                c.execute("UPDATE leads SET demo_first_open=? WHERE id=?", (old, lid))
            status, body = get("/demo/clock-token")
            self.assertEqual(status, 410)
            self.assertIn(b"expired", body)
            self.assertEqual(get("/demo/clock-token", "Twitterbot/1.0")[0], 410)
            self.assertEqual(get("/demo/clock-token?o=1")[0], 200)
            # a paid (claimed) site never expires
            with db.conn() as c:
                c.execute("UPDATE leads SET claimed=1 WHERE id=?", (lid,))
            self.assertEqual(get("/demo/clock-token")[0], 200)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_demo_serves_stored_html_without_rebuild(self):
        html, _ = generate_site(
            "Taqueria Test", "123 Main St", "(713) 555-0100",
            "restaurant", 4.5, "houston", use_ai=False)
        self._seed_demo(html=html, token="cached-token")
        httpd = self._serve()
        try:
            with patch.object(server.Handler, "rebuild_demo",
                              side_effect=AssertionError("must not rebuild")):
                status, body, headers = self._get(httpd, "/demo/cached-token")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("x-demo-cache"), "hit")
            self.assertIn("s-maxage=60", headers.get("cache-control", ""))
            self.assertIn("stale-while-revalidate", headers.get("cache-control", ""))
            self.assertEqual(headers.get("cdn-cache-control"), server.DEMO_CACHE_CONTROL)
            self.assertEqual(headers.get("vercel-cdn-cache-control"),
                             server.DEMO_CACHE_CONTROL)
            self.assertIn("db;dur=", headers.get("server-timing", ""))
            self.assertIn(b"Taqueria Test", body)
            self.assertIn(b"data-menu-source", body)
            self.assertIn(b"preview-claim", body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_demo_rebuild_skips_places_and_menu_enrich(self):
        self._seed_demo(html="<html>OLD GENERIC</html>", token="no-enrich")
        httpd = self._serve()
        try:
            with patch("generator._lookup_place") as place, \
                 patch("generator._lookup_menu") as menu:
                status, body, headers = self._get(httpd, "/demo/no-enrich")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("x-demo-cache"), "miss")
            place.assert_not_called()
            menu.assert_not_called()
            self.assertIn(b"Taqueria Test", body)
            self.assertIn(b"data-menu-source", body)
            self.assertIn(b"Sample prices", body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_call_list_holds_uncontacted_phone_leads_only(self):
        db.ensure_schema()
        def lead(name, **kw):
            bid = db.upsert_business(google_place_id=name, name=name, city="houston")
            lid = db.create_lead(bid, name=name, city="houston", category="cafe",
                                 **{k: v for k, v in kw.items() if k != "site"})
            db.create_demo_site(lid, bid, "<html></html>", "tok" + name)
            db.update_lead(lid, status="site_generated", demo_token="tok" + name,
                           website_status=kw.pop("site", "none"))
            return lid
        want = lead("Phone", phone="(713) 555-0100")
        lead("NoPhone")
        unsure = lead("Unsure", phone="713-555-0102", site="unknown")
        dead = lead("Dead", phone="713-555-0101")
        db.update_lead(dead, status="dead")

        self.assertEqual([c["id"] for c in server.board_payload()["calls"]], [want])
        self.assertEqual([l["id"] for l in db.leads_needing_email()], [want, unsure])

        httpd = self._serve()
        try:
            with patch.object(server, "BOARD_KEY", "k"):
                conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=5)
                conn.request("POST", "/api/lead?k=k", json.dumps(
                    {"id": want, "status": "proposed", "notes": "texted"}),
                    {"content-type": "application/json"})
                self.assertEqual(conn.getresponse().status, 200)
        finally:
            httpd.shutdown()
        self.assertEqual(server.board_payload()["calls"], [])
        self.assertEqual([l["id"] for l in db.leads_needing_email()], [unsure])

    def test_empty_turso_url_uses_local_file(self):
        local = Path(tempfile.mkdtemp()) / "ephemeral.db"
        with patch.object(db, "TURSO_DATABASE_URL", ""), \
             patch.object(db, "_LOCAL_DB", str(local)):
            db._schema_ready = False
            db.ensure_schema()
            stats = db.get_stats()
            self.assertEqual(stats["leads"], 0)
            self.assertTrue(local.exists())

    def test_unsubscribe_get(self):
        httpd = self._serve()
        try:
            status, body, _ = self._get(httpd, "/unsubscribe?e=owner@example.com")
            self.assertEqual(status, 200)
            self.assertIn(b"Stop emails", body)
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_homepage_mailto_uses_reply_to(self):
        httpd = self._serve()
        try:
            with patch.object(landing, "REPLY_TO", "owner@example.com"), \
                 patch.object(landing, "FROM_EMAIL", "onboarding@resend.dev"):
                # preview_contact_email reads module-level names
                with patch.object(server, "preview_contact_email",
                                  lambda: "owner@example.com"):
                    _, body, _ = self._get(httpd, "/")
            self.assertIn(b"mailto:owner@example.com", body)
        finally:
            httpd.shutdown()
            httpd.server_close()


class ServableDemoHtmlTests(unittest.TestCase):
    def test_rejects_stubs_and_accepts_generated_sites(self):
        self.assertFalse(server.servable_demo_html(None))
        self.assertFalse(server.servable_demo_html("<html>House Specialty OLD</html>"))
        self.assertFalse(server.servable_demo_html("<!DOCTYPE html><html></html>"))
        html, _ = generate_site(
            "Thien An Sandwiches", "2611 San Jacinto St", "(713) 522-7007",
            "restaurant", 4.5, "houston", use_ai=False)
        self.assertTrue(server.servable_demo_html(html, "Thien An Sandwiches"))
        self.assertFalse(server.servable_demo_html(html, "Yale Street Grill"))


class ContactEmailTests(unittest.TestCase):
    def test_prefers_reply_to(self):
        with patch.object(landing, "REPLY_TO", "replies@studio.test"), \
             patch.object(landing, "FROM_EMAIL", "from@studio.test"):
            self.assertEqual(landing.preview_contact_email(), "replies@studio.test")

    def test_skips_resend_sandbox_from(self):
        with patch.object(landing, "REPLY_TO", ""), \
             patch.object(landing, "FROM_EMAIL", "onboarding@resend.dev"):
            self.assertEqual(landing.preview_contact_email(), "")

    def test_uses_real_from_when_no_reply_to(self):
        with patch.object(landing, "REPLY_TO", ""), \
             patch.object(landing, "FROM_EMAIL", "hello@studio.test"):
            self.assertEqual(landing.preview_contact_email(), "hello@studio.test")


if __name__ == "__main__":
    unittest.main()
