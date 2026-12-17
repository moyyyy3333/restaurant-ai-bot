"""
Turn saved demos into full-site previews (epic.epic) for leads the website
check has cleared. Content is not regenerated: real menus and hours stay.

    python3 scripts/epic_demos.py                 # dry run: cleared leads with a phone
    python3 scripts/epic_demos.py --write
    python3 scripts/epic_demos.py --ids 5,8,17 --write

Each page is re-read right before its write and only updated if it still
matches what was read (AGENTS.md §3). Safe to re-run: epic is idempotent.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from epic import epic  # noqa: E402

CLEARED = ("SELECT id, name, demo_token FROM leads WHERE status = 'site_generated' "
           "AND website_status IN ('none','social_only') AND phone != '' AND demo_token IS NOT NULL")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--ids", default="", help="lead ids, comma separated (default: every cleared lead with a phone)")
    args = ap.parse_args()

    with db.conn() as c:
        if args.ids:
            ids = [int(x) for x in args.ids.split(",") if x.strip()]
            marks = ",".join("?" * len(ids))
            rows = c.execute(f"SELECT id, name, demo_token FROM leads WHERE id IN ({marks}) "
                             "AND demo_token IS NOT NULL", ids).fetchall()
        else:
            rows = c.execute(CLEARED).fetchall()
    changed = same = skipped = 0
    for lead_id, name, tok in [(r[0], r[1], r[2]) for r in rows]:
        with db.conn() as c:
            row = c.execute("SELECT html FROM demo_sites WHERE token = ?", (tok,)).fetchone()
            old = (row[0] if row else "") or ""
            new = epic(old)
            if not old or new == old:
                same += 1
                continue
            if not args.write:
                changed += 1
                print(f"  would upgrade {lead_id} {name}")
                continue
            cur = c.execute("UPDATE demo_sites SET html = ? WHERE token = ? AND html = ?", (new, tok, old))
            if getattr(cur, "rowcount", 1) == 0:
                skipped += 1
            else:
                changed += 1
                print(f"  upgraded {lead_id} {name}")
    verb = "upgraded" if args.write else "would upgrade"
    print(f"{verb}: {changed}   already current: {same}   changed underneath, skipped: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
