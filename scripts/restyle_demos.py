"""
Apply the current finish (polish.restyle) to demo pages already saved in
demo_sites.html. Content is not regenerated: real menus, hours and copy stay.

    python3 scripts/restyle_demos.py            # dry run, prints counts
    python3 scripts/restyle_demos.py --write    # save changed pages

Each page is re-read right before its write and only updated if it still
matches what was restyled (AGENTS.md §3). Safe to re-run: restyle is idempotent.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from polish import restyle  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    with db.conn() as c:
        tokens = [r[0] for r in c.execute("SELECT token FROM demo_sites ORDER BY id").fetchall()]
    if args.limit:
        tokens = tokens[:args.limit]
    changed = same = skipped = 0
    for tok in tokens:
        with db.conn() as c:
            row = c.execute("SELECT html FROM demo_sites WHERE token = ?", (tok,)).fetchone()
            old = (row[0] if row else "") or ""
            new = restyle(old)
            if not old or new == old:
                same += 1
                continue
            if not args.write:
                changed += 1
                continue
            cur = c.execute("UPDATE demo_sites SET html = ? WHERE token = ? AND html = ?",
                            (new, tok, old))
            if getattr(cur, "rowcount", 1) == 0:
                skipped += 1
            else:
                changed += 1
    verb = "restyled" if args.write else "would restyle"
    print(f"{verb}: {changed}   already current: {same}   changed underneath, skipped: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
