"""Text verified leads from this Mac's Messages app (the founder's own number).

Why: the bot's Render server cannot send SMS (no Twilio). This Mac can, for free.
Each run: (1) find landline bounces from earlier texts and put those leads back on the call
list, (2) text up to --max verified leads, business hours only, (3) check delivery.

    python scripts/mac_texter.py            # DRY: prints who it would text, sends nothing
    python scripts/mac_texter.py --live     # really texts
Live also needs ~/.lws-texting-live to exist (go-live switch; delete it to stop everything).
Needs: Messages signed in with SMS forwarding, Full Disk Access for the Python running it.
"""
import argparse, os, re, sqlite3, subprocess, sys, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.environ.get("LWS_ENV", os.path.expanduser("~/Projects/restaurant-ai-bot/.env")))
import db  # noqa: E402

BASE = "https://restaurant-ai-bot-n844.onrender.com"   # demo links; the local .env points at localhost
SMS_ACCOUNT = os.environ.get("LWS_SMS_ACCOUNT", "2324E55E-CBFF-44FB-AD50-E3AB8C4FCA7D")  # this Mac's SMS service
CT = ZoneInfo("America/Chicago")
FIRST_HOUR, LAST_HOUR = 10, 18        # Central; 6 PM Central = 7 PM in Miami
DAILY_CAP = 20                        # a personal number gets flagged as spam above this
SWITCH = os.path.expanduser("~/.lws-texting-live")
CHAT_DB = os.path.expanduser("~/Library/Messages/chat.db")
TAG = "texted by Mac"                 # leads_needing_email skips notes containing 'texted'


def body(name, token):  # same words as the board's Text button
    return (f"Hi! I made a free sample website for {name}. Have a look: {BASE}/demo/{token} "
            "If you like it I can make it yours. Reply STOP and I won't text again.")


def chat_rows(sql, args=()):
    con = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def bounced_numbers():
    """Numbers the carrier told us are not mobile ('<number> Error Invalid Number')."""
    found = set()
    for text, ab in chat_rows("SELECT text, attributedBody FROM message WHERE is_from_me=0 "
                              "AND date > (strftime('%s','now','-3 days')-978307200)*1000000000"):
        blob = (text or "").encode() + (ab or b"")
        for m in re.finditer(rb"1?(\d{10}) Error Invalid Number", blob):
            found.add(m.group(1).decode())
    return found


def mark_landlines():
    bad, n = bounced_numbers(), 0
    with db.conn() as c:
        rows = c.execute("SELECT id, phone, notes FROM leads WHERE notes LIKE ?", (f"%{TAG}%",)).fetchall()
    for lead_id, phone, notes in rows:
        notes = notes or ""
        if "landline" in notes or re.sub(r"\D", "", phone or "")[-10:] not in bad:
            continue
        with db.conn() as c:   # back to the call list: status site_generated, but 'landline' keeps the bot off it
            c.execute("UPDATE leads SET status='site_generated', notes=? WHERE id=?",
                      (notes + " | landline: text bounced, call instead", lead_id))
        n += 1
    return n


def todays_count():
    day = datetime.now(CT).strftime("%Y-%m-%d")
    with db.conn() as c:
        return c.execute("SELECT COUNT(*) FROM leads WHERE notes LIKE ?", (f"%{TAG} {day}%",)).fetchone()[0]


def eligible(limit):
    with db.conn() as c:
        rows = c.execute(
            "SELECT id, name, phone, demo_token, status, notes FROM leads "
            "WHERE status='site_generated' AND website_status IN ('none','social_only') "
            "AND (email IS NULL OR email='') AND demo_token IS NOT NULL AND phone IS NOT NULL AND phone!='' "
            "AND COALESCE(notes,'') NOT LIKE '%landline%' AND COALESCE(notes,'') NOT LIKE '%texted%' "
            "AND COALESCE(notes,'') NOT LIKE '%called%' AND COALESCE(notes,'') NOT LIKE '%emailed%' "
            "ORDER BY id LIMIT ?", (limit * 3,)).fetchall()   # extra: some phones will not be 10 digits
    out = []
    for r in rows:
        d = re.sub(r"\D", "", r[2])[-10:]
        if len(d) == 10:
            out.append((r[0], r[1], d, r[3], r[4], r[5] or ""))
    return out[:limit]


def send(number, msg):
    script = ('on run {n, m}\n tell application "Messages"\n'
              f' send m to participant n of account id "{SMS_ACCOUNT}"\n end tell\nend run')
    return subprocess.run(["osascript", "-e", script, number, msg], capture_output=True, text=True)


def delivered(number):
    rows = chat_rows("SELECT m.is_sent, m.error FROM message m JOIN handle h ON m.handle_id=h.ROWID "
                     "WHERE m.is_from_me=1 AND h.id LIKE ? ORDER BY m.date DESC LIMIT 1", ("%" + number,))
    return bool(rows) and rows[0][0] == 1 and not rows[0][1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--max", type=int, default=4, help="texts per run")
    a = ap.parse_args()
    live = a.live and os.path.exists(SWITCH)
    if a.live and not live:
        print(f"--live given but {SWITCH} does not exist: running DRY")
    now = datetime.now(CT)
    print(f"{now:%Y-%m-%d %H:%M} CT  mode={'LIVE' if live else 'DRY'}")
    if live:   # no history access = cannot confirm delivery = would re-text the same lead next run
        try: chat_rows("SELECT 1")
        except Exception as e:
            print("cannot read Messages history (grant Full Disk Access); sending nothing:", e); return 1
    print("landlines moved to the call list:", mark_landlines() if live else "(skipped in dry run)")
    if not (FIRST_HOUR <= now.hour < LAST_HOUR) or now.weekday() == 6:
        print("outside text hours (Mon-Sat 10:00-18:00 Central): nothing sent"); return 0
    room = DAILY_CAP - todays_count()
    leads = eligible(max(0, min(a.max, room)))
    print(f"cap room today: {room}; ready to text now: {len(leads)}")
    if live and leads:
        try: urllib.request.urlopen(BASE + "/health", timeout=120).read()   # wake the demo site first
        except Exception as e: print("warm-up failed:", e)
    for lead_id, name, number, token, status, notes in leads:
        if not live:
            print(f"  would text lead {lead_id} {name} ({len(body(name, token))} chars)"); continue
        p = send(number, body(name, token))
        if p.returncode:
            print(f"  lead {lead_id} {name}: SEND ERROR {p.stderr.strip()[:120]}; stopping"); return 1
        time.sleep(20)
        ok = delivered(number)
        stamp = datetime.now(CT).strftime("%Y-%m-%d %H:%M CT")
        if ok:
            with db.conn() as c:
                c.execute("UPDATE leads SET status='proposed', notes=? WHERE id=? AND status=?",
                          ((notes + " | " if notes else "") + f"{TAG} {stamp}", lead_id, status))
        print(f"  lead {lead_id} {name}: {'sent' if ok else 'NOT delivered (left alone)'}")
        time.sleep(25)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
