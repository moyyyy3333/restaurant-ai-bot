#!/usr/bin/env python3
"""Second opinion on "this business has no website", from two independent sources.

verify_leads.py asks Google once and trusts the first result by name. This
asks harder, because pitching "you have no website" to a business that has one
is the worst mistake this bot can make:

  1. Google Places, top 5 results, matched by PHONE first, then by name within
     the same state. Also catches permanently closed businesses.
  2. The business's own likely web address (topgunplumbing.com, ...): does it
     resolve, and does the page carry their phone number or their name + city?

Verdicts (same vocabulary as the rest of the bot):
  has_site     a matched Google listing shows a live site, or a guessed domain is theirs
  social_only  Google lists only a Facebook / Instagram / delivery page
  closed       Google says permanently closed
  none         Google matched the business, lists no site, and no domain was found
  unknown      could not match the business, or a site could not be read: never pitched
  unchecked    Google could not be asked (daily quota); --apply holds these as unknown

    python3 scripts/deep_verify.py --out results.json            # look, write nothing
    python3 scripts/deep_verify.py --resume results.json --out results.json   # next day
    python3 scripts/deep_verify.py --apply results.json          # write verdicts

Not covered: Yelp and web search engines refuse automated lookups without a
paid key. One Google call per lead (~$0.035).
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from scanner.scanner import deep_check  # noqa: E402


def leads() -> list:
    with db.conn() as c:
        rows = c.execute(
            "SELECT id, name, phone, address, city, status, website_status FROM leads "
            "WHERE status NOT IN ('dead','sold') ORDER BY id").fetchall()
    keys = ("id", "name", "phone", "address", "city", "status", "website_status")
    return [{k: (r[i] if i == 0 else r[i] or "") for i, k in enumerate(keys)} for r in rows]


def apply(path: str):
    done = skipped = 0
    for r in json.load(open(path)):
        if r["verdict"] == "unchecked":
            # Not confirmed either way: hold it back until it is.
            fields = {"website_status": "unknown"}
        else:
            fields = {"website_verified_at": db.now()}
            if r["verdict"] != "closed":
                fields["website_status"] = r["verdict"]
        if r["verdict"] in ("has_site", "closed") and r["was"][0] in ("new", "site_generated"):
            fields["status"] = "dead"
        cols = ", ".join(f"{k} = ?" for k in fields)
        with db.conn() as c:
            # Only if nobody changed the lead since we looked at it.
            cur = c.execute(f"UPDATE leads SET {cols} WHERE id = ? AND status = ? "
                            "AND COALESCE(website_status,'') = ?",
                            (*fields.values(), r["id"], r["was"][0], r["was"][1]))
            if getattr(cur, "rowcount", 1) == 0:
                skipped += 1
            else:
                done += 1
    print(f"applied: {done}   changed underneath, skipped: {skipped}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", help="write verdicts to this JSON file")
    p.add_argument("--apply", metavar="RESULTS", help="write the verdicts in this file to the DB")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--resume", metavar="RESULTS",
                   help="keep the answers in this file, ask again only where Google was not reached")
    a = p.parse_args()
    if a.apply:
        return apply(a.apply)
    kept = {}
    if a.resume:
        kept = {r["id"]: r for r in json.load(open(a.resume))
                if r["verdict"] != "unchecked" and "google error" not in r["why"]}
    todo = [l for l in leads() if l["id"] not in kept][:a.limit or None]
    print(f"{len(todo)} leads, est. Google cost ${len(todo) * 0.035:.2f}")
    with ThreadPoolExecutor(8) as pool:
        results = list(kept.values()) + list(pool.map(deep_check, todo))
    tally = {}
    for r in results:
        tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
    print("verdicts:", tally)
    if a.out:
        Path(a.out).write_text(json.dumps(results, indent=1))
        print("wrote", a.out)


if __name__ == "__main__":
    main()
