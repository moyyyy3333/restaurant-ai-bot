import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import db
import pipeline
import server
from scanner import scanner


_TMP = Path(tempfile.mkdtemp()) / "pipeline-test.db"


class PipelineDryRunTests(unittest.TestCase):
    def setUp(self):
        db.TURSO_DATABASE_URL = str(_TMP)
        db.TURSO_AUTH_TOKEN = "test-token"
        db._schema_ready = False
        if _TMP.exists():
            _TMP.unlink()
        db.init_db()

    def _seed_ready_lead(self, email="owner@example.test", phone=""):
        bid = db.upsert_business(
            google_place_id="pipeline-place", name="Truthful Cafe",
            address="100 Main", city="houston", category="cafe",
            website_status="none")
        lead_id = db.create_lead(
            bid, name="Truthful Cafe", email=email, phone=phone,
            address="100 Main", city="houston", category="cafe",
            website_status="none")
        db.update_lead(
            lead_id, demo_token="dry-token", status="site_generated")
        return lead_id

    def test_zero_send_limit_reports_without_sending(self):
        self._seed_ready_lead()
        with patch("scanner.scanner.check_website", return_value=("none", "")), \
             patch("emailer.send_proposal", side_effect=AssertionError("must not send")):
            report = pipeline.run_daily(send_limit=0, scan_budget=0)
        self.assertTrue(report["ok"])
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["would_send"], 1)
        self.assertEqual(report["proposals_sent"], 0)

    def test_phone_only_lead_is_a_pipeline_candidate(self):
        lead_id = self._seed_ready_lead(email="", phone="+17135550100")
        candidates = db.leads_needing_email()
        self.assertEqual([row["id"] for row in candidates], [lead_id])

    def _seed(self, name, place, phone="(713) 555-0199", status="new", website="unknown"):
        bid = db.upsert_business(google_place_id=place, name=name, address="1 Main St", city="houston",
                                 category="cafe", website_status=website)
        lid = db.create_lead(bid, name=name, phone=phone, address="1 Main St", city="houston",
                             category="cafe", website_status=website)
        db.update_lead(lid, status=status, website_status=website)
        return lid

    def test_verification_runs_before_demos_and_is_independent_of_send_limit(self):
        clean = self._seed("Clean Cafe", "p1")
        has_site = self._seed("Has Site Cafe", "p2")
        quota = self._seed("Quota Cafe", "p3")
        verdicts = {clean: "none", has_site: "has_site", quota: "unchecked"}

        def fake_check(lead):
            return {"id": lead["id"], "verdict": verdicts[lead["id"]]}

        with patch("scanner.scanner.deep_check", side_effect=fake_check), \
             patch("generator.generate_site", return_value=("<html>demo</html>", "tok-clean")) as gen, \
             patch("scanner.scanner.check_website", return_value=("none", "")):
            report = pipeline.run_daily(send_limit=0, scan_budget=0)
        self.assertEqual(report["verified"], {"none": 1, "has_site": 1, "unchecked": 1})
        with db.conn() as c:
            row = lambda i: tuple(c.execute("SELECT status, website_status FROM leads WHERE id=?", (i,)).fetchone())
            self.assertEqual(row(has_site), ("dead", "has_site"))
            self.assertEqual(row(quota), ("new", "unknown"))      # nothing learned, tried again tomorrow
            self.assertEqual(row(clean)[1], "none")
        self.assertEqual(gen.call_count, 1)                       # a demo only for the cleared lead

    def test_verification_skips_leads_without_a_phone_and_leads_already_contacted(self):
        self._seed("No Phone Cafe", "p4", phone="")
        self._seed("Contacted Cafe", "p5", status="proposed")
        self.assertEqual(db.leads_needing_verification(), [])

    def test_one_failed_write_does_not_abort_the_rest_of_the_run(self):
        first = self._seed_ready_lead(email="a@example.test")
        bid = db.upsert_business(google_place_id="second", name="Second Cafe", address="2 Main", city="houston",
                                 category="cafe", website_status="none")
        second = db.create_lead(bid, name="Second Cafe", email="b@example.test", address="2 Main", city="houston",
                                category="cafe", website_status="none")
        db.update_lead(second, demo_token="tok2", status="site_generated")
        real = db.update_lead

        def flaky(lead_id, **kw):
            if lead_id == first and kw.get("website_status") == "none" and "website_verified_at" not in kw:
                raise ValueError("network blip")
            return real(lead_id, **kw)

        with patch("scanner.scanner.check_website", return_value=("none", "")), \
             patch("pipeline.db.update_lead", side_effect=flaky):
            report = pipeline.run_daily(send_limit=0, scan_budget=0)
        self.assertEqual([e["stage"] for e in report["errors"]], ["send"])
        self.assertEqual(report["would_send"], 1)          # the second lead still went through

    def test_already_pitched_and_landline_leads_are_never_auto_contacted(self):
        fresh = self._seed("Fresh Cafe", "q1", phone="(713) 555-0201", status="site_generated")
        pitched = self._seed("Pitched Cafe", "q2", phone="(713) 555-0202", status="proposed")
        landline = self._seed("Landline Cafe", "q3", phone="(713) 555-0203", status="site_generated")
        db.update_lead(landline, notes="texted from the call list 2026-12-17 10:00 CT | landline: text bounced")
        texted = self._seed("Texted Cafe", "q4", phone="(713) 555-0204", status="site_generated")
        db.update_lead(texted, notes="texted from the call list 2026-12-17 05:01 CT")
        for lid in (fresh, pitched, landline, texted):
            db.update_lead(lid, demo_token=f"tok{lid}")
        self.assertEqual([r["id"] for r in db.leads_needing_email()], [fresh])

    def test_a_lead_changed_underneath_is_not_overwritten(self):
        lid = self._seed("Raced Cafe", "p6")
        db.update_lead(lid, status="sold")
        self.assertFalse(db.apply_verification(lid, "new", "unknown", "has_site"))

    def test_daily_budget_stops_at_limit(self):
        self.assertTrue(db.consume_daily_budget("test_provider", 2))
        self.assertTrue(db.consume_daily_budget("test_provider", 2))
        self.assertFalse(db.consume_daily_budget("test_provider", 2))

    def test_protected_endpoint_header_forces_zero_send_limit(self):
        fake = SimpleNamespace(
            headers={
                "X-Pipeline-Dry-Run": "true",
                "X-Pipeline-Scan-Budget": "1",
                "X-Pipeline-Scan-Results": "1",
                "X-Pipeline-Work-Limit": "1",
            },
            json_out=lambda status, report: (status, report),
        )
        with patch("pipeline.run_daily", return_value={"ok": True}) as run:
            status, _report = server.Handler.run_pipeline(fake)
        self.assertEqual(status, 200)
        run.assert_called_once_with(
            send_limit=0, scan_budget=1, scan_max_results=1, work_limit=1)

    def test_discovery_probe_limits_results_per_area(self):
        with patch("scanner.scanner.scan_area", return_value=0) as scan, \
             patch("scanner.scanner.time.sleep"):
            scanner.daily_scan_sample(
                budget=1, cities=["houston"], categories=["restaurant"],
                max_results=1)
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(scan.call_args.kwargs["max_results"], 1)


if __name__ == "__main__":
    unittest.main()
