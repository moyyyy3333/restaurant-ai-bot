"""
Proposal emails via Resend.

This sends commercial email to businesses that did not ask for it, which in the
US means CAN-SPAM applies. The law is short and cheap to comply with, and the
penalties are per-email, so compliance is built into send_proposal() rather than
left to the caller:

  * accurate From / Reply-To, no deceptive subject line
  * clear disclosure that it's an unsolicited offer
  * a working one-click opt-out (List-Unsubscribe + visible link)
  * a real postal address
  * suppression list checked before every send, honored permanently

If SENDER_POSTAL_ADDRESS is unset, sending is refused — that's a required field,
not a nice-to-have.
"""

import html
import json
import urllib.error
import urllib.parse
import urllib.request

import db
from config import (CARE_MONTHLY_USD, CARE_YEARLY_USD, FROM_EMAIL, FROM_NAME,
                    BUILD_PRICE_USD, RESEND_API_KEY, REPLY_TO, SENDER_POSTAL_ADDRESS,
                    UNSUBSCRIBE_BASE, TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
                    TWILIO_DAILY_BUDGET, TWILIO_FROM)

_TRADE_WORDS = {
    "auto", "plumber", "electrician", "roofer", "locksmith", "barber", "salon",
    "gym", "hardware", "dry_cleaning",
}

RESEND_URL = "https://api.resend.com/emails"
TWILIO_URL = "https://api.twilio.com/2010-04-01/Accounts"


def send_sms(phone: str, body: str) -> bool:
    """Send an SMS via Twilio. Returns True on success."""
    if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_FROM:
        return False
    if not phone:
        return False
    if not db.consume_daily_budget("twilio", TWILIO_DAILY_BUDGET):
        print("  ! Twilio daily budget exhausted")
        return False
    payload = {
        "To": phone,
        "From": TWILIO_FROM,
        "Body": body,
    }
    req = urllib.request.Request(
        f"{TWILIO_URL}/{TWILIO_ACCOUNT_SID}/Messages.json",
        data=urllib.parse.urlencode(payload).encode(),
        method="POST",
        headers={
            "Authorization": "Basic " + __import__("base64").b64encode(
                f"{TWILIO_ACCOUNT_SID}:{TWILIO_AUTH_TOKEN}".encode()
            ).decode(),
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read())
            return "sid" in data
    except Exception as e:
        print(f"  ! Twilio SMS failed: {e}")
        return False


def unsubscribe_url(email: str) -> str:
    from urllib.parse import quote
    return f"{UNSUBSCRIBE_BASE}/unsubscribe?e={quote(email)}"


def _biz_word(category: str) -> str:
    """Singular label for copy. Local businesses, not food-only."""
    c = (category or "").strip().lower()
    if c == "cafe":
        return "cafe"
    if c in ("restaurant", "restaurants", "bakery"):
        return "restaurant"
    if c in _TRADE_WORDS or c == "shop":
        return "shop"
    if c in ("business", ""):
        return "business"
    return c.rstrip("s") or "business"


def _subject_for(word: str) -> str:
    if word == "cafe":
        return "Your cafe deserves a real website"
    if word == "restaurant":
        return "Your restaurant deserves a real website"
    if word == "shop":
        return "Your shop deserves a real website"
    return "Your business deserves a real website"


def build_sms(business_name: str, demo_url: str) -> str:
    """Growth SMS line for Twilio (STOP opt-out)."""
    return (
        f"{business_name} — free sample website preview (not published): {demo_url} "
        f"Reply STOP to opt out."
    )


def build_email(business_name: str, demo_url: str, owner_email: str,
                category: str = "business", city: str = "", reply_to: str = "") -> tuple[str, str, str]:
    """Returns (subject, html_body, text_body). Growth pack 2026-09-05."""
    e = lambda s: html.escape(str(s or ""))
    name = e(business_name)
    word = _biz_word(category)          # restaurant | cafe | shop | business
    words = {"business": "businesses", "shop": "shops"}.get(word, word + "s")
    city_bit = f" in {city.title()}" if city else ""
    city_bit_html = f" in {e(city.title())}" if city else ""
    unsub = unsubscribe_url(owner_email)
    reply_to = reply_to.strip() or REPLY_TO

    # Subject A (cafe tweak). Honest B kept for A/B later:
    # f"A sample website for {business_name} (free, nothing published)"
    subject = _subject_for(word)

    text = f"""Hi — I build simple websites for local {words}{city_bit}.

I noticed {business_name} doesn't have a website yet — mostly a listing. I put together a free sample page so people can find your hours, menu, and how to get there. Nothing is published; no obligation:

{demo_url}

Having a site is a pain — hosting, SSL, keeping hours current.
${BUILD_PRICE_USD} one-time builds the site (we finish your menu, hours, and photos).
Care ${CARE_MONTHLY_USD}/mo takes that off your plate (or ${CARE_YEARLY_USD}/yr) — hosting, SSL, monitoring, and small menu/hours tweaks so it stays live.
If it's not for you, ignore this — or use the opt-out link and I won't email again.

{FROM_NAME}
{f'Reply to: {reply_to}' if reply_to else ''}

---
This is an unsolicited business proposal sent to a publicly listed business address.
Opt out permanently: {unsub}
{SENDER_POSTAL_ADDRESS}
"""

    body = f"""<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f4f4f5">
<div style="max-width:560px;margin:0 auto;padding:32px 24px;font-family:-apple-system,
BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;color:#1a1a1a;line-height:1.62">
  <p style="margin:0 0 16px">Hi — I build simple websites for local {e(words)}{city_bit_html}.</p>

  <p style="margin:0 0 16px">I noticed <b>{name}</b> doesn't have a website yet — mostly a listing.
  I put together a free sample page so people can find your hours, menu, and how to get there.
  Nothing is published; no obligation.</p>

  <p style="margin:24px 0"><a href="{e(demo_url)}"
    style="background:#1a1410;color:#e8b04b;padding:13px 28px;border-radius:6px;
    text-decoration:none;font-weight:600;display:inline-block">See your free sample</a></p>

  <p style="margin:0 0 16px">Having a site is a pain — hosting, SSL, keeping hours current.</p>
  <p style="margin:0 0 16px"><b>${BUILD_PRICE_USD}</b> one-time builds the site (we finish your menu, hours, and photos).</p>
  <p style="margin:0 0 16px">Care <b>${CARE_MONTHLY_USD}/mo</b> takes that off your plate
  (or <b>${CARE_YEARLY_USD}/yr</b>) — hosting, SSL, monitoring, and small menu/hours tweaks so it stays live.</p>

  <p style="margin:0 0 24px">If it's not for you, ignore this — or use the opt-out link and I won't email again.</p>

  <p style="margin:0 0 4px">— {e(FROM_NAME)}</p>
  {f'<p style="margin:0 0 24px;color:#666">Reply directly to this email: {e(reply_to)}</p>' if reply_to else ''}

  <hr style="border:none;border-top:1px solid #ddd;margin:28px 0 16px">
  <p style="margin:0 0 8px;font-size:12px;color:#777">
    This is an unsolicited business proposal sent to a publicly listed business address.
    You can <a href="{e(unsub)}" style="color:#777">opt out permanently</a> and you won't be
    contacted again.
  </p>
  <p style="margin:0;font-size:12px;color:#777">{e(SENDER_POSTAL_ADDRESS)}</p>
</div></body></html>"""

    return subject, body, text


def send_proposal(business_name: str, demo_url: str, owner_email: str,
                  category: str = "business", city: str = "", lead_id=None, reply_to: str = ""):
    """Returns provider message id on success, None on failure/refusal."""
    owner_email = (owner_email or "").strip()

    if not RESEND_API_KEY:
        print("! RESEND_API_KEY not set")
        return None
    if not owner_email or "@" not in owner_email:
        print("! invalid recipient")
        return None
    if not SENDER_POSTAL_ADDRESS:
        print("! SENDER_POSTAL_ADDRESS is empty — required in commercial email (CAN-SPAM). "
              "Set it in .env before sending.")
        return None
    if db.is_suppressed(owner_email):
        print(f"! {owner_email} opted out previously — not sending")
        return None

    subject, body, text = build_email(business_name, demo_url, owner_email, category, city, reply_to)
    payload = {
        "from": f"{FROM_NAME} <{FROM_EMAIL}>",
        "to": [owner_email],
        "subject": subject,
        "html": body,
        "text": text,
        # One-click unsubscribe: required by Gmail/Yahoo bulk-sender rules and
        # it keeps you out of the spam folder.
        "headers": {
            "List-Unsubscribe": f"<{unsubscribe_url(owner_email)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    }
    effective_reply_to = reply_to.strip() or REPLY_TO
    if effective_reply_to:
        payload["reply_to"] = effective_reply_to

    req = urllib.request.Request(
        RESEND_URL, json.dumps(payload).encode(),
        {"Authorization": f"Bearer {RESEND_API_KEY}",
         "Content-Type": "application/json",
         # Resend sits behind Cloudflare, which 403s (error 1010)
         # on urllib's default agent. Without this every send
         # failed silently and nothing was ever delivered.
         "User-Agent": "local-web-studio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        mid = data.get("id")
        db.log_email(lead_id, owner_email, subject, mid, "sent")
        print(f"sent to {owner_email} (id {mid})")
        return mid
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:300]
        print(f"! Resend {e.code}: {detail}")
        db.log_email(lead_id, owner_email, subject, None, f"error {e.code}")
        return None
    except Exception as ex:
        print(f"! send failed: {ex}")
        db.log_email(lead_id, owner_email, subject, None, "error")
        return None


def send_welcome_email(
    business_name: str,
    buyer_email: str,
    amount_cents: int,
    onboarding_url: str,
    preview_url: str,
    lead_id=None,
):
    """Send the post-payment receipt summary and next-step link."""
    buyer_email = (buyer_email or "").strip()
    if not RESEND_API_KEY or not buyer_email or "@" not in buyer_email:
        return None
    if db.is_suppressed(buyer_email):
        print(f"! {buyer_email} is suppressed — not sending welcome email")
        return None
    amount = f"${amount_cents / 100:,.2f}"
    subject = f"Payment received — next steps for {business_name}"
    text = f"""Payment received: {amount}

Thanks for claiming the website preview for {business_name}.

Confirm your business details here:
{onboarding_url}

Your preview remains available here:
{preview_url}

We target launch within 48 hours after receiving your details.

{FROM_NAME}
{SENDER_POSTAL_ADDRESS}
"""
    body = f"""<!DOCTYPE html><html><body style="font:16px/1.6 -apple-system,sans-serif;color:#211d19">
<div style="max-width:560px;margin:32px auto;padding:0 20px">
<p style="color:#68706a">Payment received · {html.escape(amount)}</p>
<h1 style="font-size:26px">Next steps for {html.escape(business_name)}</h1>
<p>Thanks for claiming your website preview. Confirm your hours, contact details,
menu, photos, and domain so we can prepare it for launch.</p>
<p><a href="{html.escape(onboarding_url)}" style="display:inline-block;background:#211d19;color:#fff;
padding:12px 18px;border-radius:8px;text-decoration:none">Start onboarding</a></p>
<p>We target launch within 48 hours after receiving your details.</p>
<p><a href="{html.escape(preview_url)}">View your preview</a></p>
<hr style="border:0;border-top:1px solid #ddd;margin:28px 0">
<p style="font-size:12px;color:#777">{html.escape(FROM_NAME)}<br>
{html.escape(SENDER_POSTAL_ADDRESS)}</p>
</div></body></html>"""
    payload = {
        "from": f"{FROM_NAME} <{FROM_EMAIL}>",
        "to": [buyer_email],
        "subject": subject,
        "html": body,
        "text": text,
    }
    if REPLY_TO:
        payload["reply_to"] = REPLY_TO
    req = urllib.request.Request(
        RESEND_URL, json.dumps(payload).encode(),
        {"Authorization": f"Bearer {RESEND_API_KEY}",
         "Content-Type": "application/json",
         # Resend sits behind Cloudflare, which 403s (error 1010)
         # on urllib's default agent. Without this every send
         # failed silently and nothing was ever delivered.
         "User-Agent": "local-web-studio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            provider_id = json.load(response).get("id")
        db.log_email(lead_id, buyer_email, subject, provider_id, "sent")
        return provider_id
    except Exception as exc:
        print(f"  ! welcome email failed: {exc}")
        db.log_email(lead_id, buyer_email, subject, None, "error")
        return None


if __name__ == "__main__":
    s, h, t = build_email("Taqueria La Esquina", "http://localhost:8080/demo/abc123",
                          "owner@example.com", "restaurant", "houston")
    print("SUBJECT:", s)
    print(t)
