"""Daily scan → build → enrich → outreach pipeline.

DAILY_SEND_LIMIT=0 is a real dry run: discovery, site generation, enrichment,
and truthfulness verification still run, but no email or SMS is sent.
"""

from datetime import datetime, timedelta

import db
from config import (
    CITIES,
    DAILY_SEND_LIMIT,
    DEMO_BASE_URL,
    DEMO_EXPIRE_HOURS,
    PIPELINE_SCAN_BUDGET,
    PIPELINE_VERIFY_LIMIT,
    PIPELINE_WORK_LIMIT,
)


VERIFY_TTL_DAYS = 30


def _fresh_verification(lead) -> str:
    """Return a still-trustworthy stored status, or "" to re-check.

    Only for statuses that are safe to act on. "unknown" is never cached:
    it means we could not tell, and that must be retried.
    """
    status = lead["website_status"]
    if status not in ("none", "social_only", "has_site"):
        return ""
    stamp = lead["website_verified_at"]
    if not stamp:
        return ""
    try:
        age = datetime.now() - datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return ""
    return status if age <= timedelta(days=VERIFY_TTL_DAYS) else ""


def verify_unknown(limit: int, errors: list) -> dict:
    """Clear unverified leads with the deep website check, in parallel.

    Runs before demos are built so nothing is generated for a business that already has a site,
    and independently of the send limit (verification used to ride on it, so 15 leads a day).
    Stops adding results once Google's daily quota answers "unchecked".
    """
    from concurrent.futures import ThreadPoolExecutor
    from scanner.scanner import deep_check

    leads = [dict(r) for r in db.leads_needing_verification(limit)]
    counts: dict = {}

    def one(lead):
        try:
            return lead, deep_check(lead)
        except Exception as exc:
            errors.append({"stage": "verify", "lead": lead["id"], "error": str(exc)})
            return lead, None

    with ThreadPoolExecutor(6) as pool:
        for lead, v in pool.map(one, leads):
            if not v or v["verdict"] == "unchecked":
                counts["unchecked"] = counts.get("unchecked", 0) + 1
                continue
            try:
                if db.apply_verification(lead["id"], lead["status"], lead["website_status"] or "", v["verdict"]):
                    counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
            except Exception as exc:  # a failed write loses one verdict, not the whole stage
                errors.append({"stage": "verify", "lead": lead["id"], "error": str(exc)})
    return counts


def run_daily(
    send_limit: int | None = None,
    scan_budget: int | None = None,
    scan_max_results: int = 20,
    work_limit: int | None = None,
) -> dict:
    from emailer import build_sms, send_proposal, send_sms
    from generator import generate_site
    from scanner.email_finder import find_email
    from scanner.scanner import check_website, daily_scan_sample

    send_limit = DAILY_SEND_LIMIT if send_limit is None else max(0, send_limit)
    scan_budget = PIPELINE_SCAN_BUDGET if scan_budget is None else max(0, scan_budget)
    dry_run = send_limit == 0
    work_limit_arg = work_limit
    work_limit = max(
        1, PIPELINE_WORK_LIMIT if work_limit is None else min(work_limit, 100))
    errors = []

    try:
        found = (
            daily_scan_sample(
                budget=scan_budget,
                max_results=max(1, min(scan_max_results, 50)),
            )
            if scan_budget
            else 0
        )
    except Exception as exc:
        found = 0
        errors.append({"stage": "scan", "error": str(exc)})

    verified = {}
    try:
        verified = verify_unknown(
            PIPELINE_VERIFY_LIMIT if work_limit_arg is None else work_limit, errors)
    except Exception as exc:
        errors.append({"stage": "verify", "error": str(exc)})

    made = []
    for lead in db.leads_needing_site(limit=work_limit):
        try:
            html_str, token = generate_site(
                name=lead["name"], address=lead["address"] or "",
                phone=lead["phone"] or "", category=lead["category"] or "restaurant",
                rating=lead["rating"], city=lead["city"] or "", lead_id=lead["id"],
                business_id=lead["business_id"], fetch_place=True)
            db.create_demo_site(
                lead["id"], lead["business_id"], html_str, token,
                template_used=lead["category"])
            db.update_lead(
                lead["id"], status="site_generated", demo_token=token,
                demo_created_at=datetime.now().isoformat(),
                demo_expires_at=(
                    datetime.now() + timedelta(hours=DEMO_EXPIRE_HOURS)
                ).isoformat())
            made.append({"lead": lead["id"], "name": lead["name"], "token": token})
        except Exception as exc:
            errors.append({"stage": "site", "lead": lead["id"], "error": str(exc)})

    enriched = []
    for lead in db.leads_missing_email(limit=work_limit * 2):
        try:
            email = find_email(
                lead["name"], lead["biz_website"], lead["website_status"])
            if email:
                db.set_email(lead["id"], lead["business_id"], email)
                enriched.append({"lead": lead["id"], "email": email})
        except Exception as exc:
            errors.append({"stage": "email_find", "lead": lead["id"], "error": str(exc)})

    sent, would_send, skipped_unknown = [], [], []
    candidate_limit = work_limit if dry_run else max(send_limit, 1)
    for lead in db.leads_needing_email(limit=candidate_limit):
        if not dry_run and len(sent) >= send_limit:
            break
        if lead["email"] and db.is_suppressed(lead["email"]):
            continue
        try:
            # A bare name matches almost nothing in Google Places; qualifying
            # with the city lifted the match rate from ~0 to ~75% in testing.
            # Without this every lead came back "unknown" and nothing sent.
            # Reuse a recent verification instead of paying Google again.
            # Bulk verification already classified these; re-checking every
            # send both wasted the spend and, when the budget ran out,
            # returned "unknown" and skipped every lead.
            cached = _fresh_verification(lead)
            if cached:
                status, _real_site = cached, ""
            else:
                locality = lead["address"] or ""
                if not locality and lead["city"]:
                    meta = CITIES.get(lead["city"], {})
                    locality = ", ".join(
                        x for x in (meta.get("name"), meta.get("state")) if x)
                status, _real_site = check_website(
                    lead["name"], locality, lead["phone"] or "", lead["city"] or "")
                if status == "closed":
                    # Permanently closed per Google: nobody to pitch.
                    db.update_lead(lead["id"], status="dead",
                                   website_verified_at=datetime.now().isoformat())
                    continue
                db.update_lead(
                    lead["id"], website_status=status,
                    website_verified_at=datetime.now().isoformat())
        except Exception as exc:
            errors.append({"stage": "verify", "lead": lead["id"], "error": str(exc)})
            continue
        try:
            if status == "has_site":
                db.update_lead(lead["id"], website_status="has_site", status="dead")
                continue
            if status == "unknown":
                db.update_lead(lead["id"], website_status="unknown")
                skipped_unknown.append({"lead": lead["id"], "name": lead["name"]})
                continue
            db.update_lead(lead["id"], website_status=status)
            url = f"{DEMO_BASE_URL}/demo/{lead['demo_token']}"
            channel = "email" if lead["email"] else "sms"
            target = lead["email"] or lead["phone"]
            if dry_run:
                would_send.append({
                    "lead": lead["id"], "name": lead["name"],
                    "channel": channel, "target": target, "demo_url": url,
                })
                continue
            if channel == "email":
                result = send_proposal(
                    business_name=str(lead["name"]), demo_url=url,
                    owner_email=lead["email"], category=lead["category"] or "business",
                    city=lead["city"] or "", lead_id=lead["id"])
            else:
                result = send_sms(
                    lead["phone"], build_sms(str(lead["name"]), url))
            if result:
                db.update_lead(
                    lead["id"], emailed=1, email_sent_at=datetime.now().isoformat(),
                    status="proposed")
                sent.append({"lead": lead["id"], channel: target})
        except Exception as exc:  # one failed write must not abort everyone behind this lead
            errors.append({"stage": "send", "lead": lead["id"], "error": str(exc)})
            continue

    return {
        "ok": not errors,
        "dry_run": dry_run,
        "scan_budget": scan_budget,
        "work_limit": work_limit,
        "send_limit": send_limit,
        "scanned_new": found,
        "verified": verified,
        "sites_generated": len(made),
        "emails_found": len(enriched),
        "proposals_sent": len(sent),
        "would_send": len(would_send),
        "skipped_unverified": len(skipped_unknown),
        "sites": made,
        "enriched": enriched,
        "sent": sent,
        "would_send_items": would_send,
        "unverified": skipped_unknown,
        "errors": errors,
    }
