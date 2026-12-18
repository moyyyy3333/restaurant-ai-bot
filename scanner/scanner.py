"""
LocationIQ (OSM-based) scanner.

Finds independent businesses whose web presence is missing or social-only —
those are the ones a demo site is actually useful to. Businesses with a real
website are skipped, not pitched.

  python -m scanner.scanner --city houston
  python -m scanner.scanner --all
"""

import argparse
import json
import os
import re
import sys
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
from config import is_chain as config_is_chain
from config import (BUSINESS_CATEGORIES, CITIES, DEFAULT_CATEGORIES, DEFAULT_CITIES,
                    GOOGLE_NEARBY_DAILY_BUDGET, GOOGLE_PLACES_API_KEY, GOOGLE_PLACES_DAILY_BUDGET,
                    LOCATIONIQ_API_KEY, LOCATIONIQ_DAILY_BUDGET,
                    category_for_types, get_city)

NEARBY_URL = "https://us1.locationiq.com/v1/nearby"
LOOKUP_URL = "https://us1.locationiq.com/v1/lookup"
GOOGLE_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"

OSM_TYPE_PREFIX = {"node": "N", "way": "W", "relation": "R"}

# OSM tags that carry a business's own site, checked in priority order.
WEBSITE_TAGS = ("website", "contact:website", "url")
PHONE_TAGS = ("phone", "contact:phone")

# Marketplaces and profiles are not a business's own site. Match on hostname
# only (not substring) so dishsociety.com / toutsuitehtx.com stay has_site.
# Branded ordering hosts (thanx.com, a shop's own toast page) are real sites.
SOCIAL_HOSTS = ("facebook.com", "instagram.com", "linktr.ee", "yelp.com",
                "doordash.com", "ubereats.com", "grubhub.com",
                "wixsite.com", "business.site")
OWN_SITE_HOSTS = ("thanx.com", "dishsociety.com", "toutsuitehtx.com")


def _get(url: str, params: dict) -> list:
    if not db.consume_daily_budget("locationiq", LOCATIONIQ_DAILY_BUDGET):
        print("    ! LocationIQ daily budget exhausted")
        return []
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full_url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode()[:300]
        print(f"    ! LocationIQ {e.code}: {detail}")
        return []
    except Exception as e:
        print(f"    ! request failed: {e}")
        return []


# Domains that serve a "this domain is for sale"/holding page. A business
# whose only web presence is one of these effectively has no website.
PARKED_HOSTS = ("sedoparking.com", "afternic.com", "godaddysites.com/parked",
                "parkingcrew.net", "bodis.com", "dan.com", "hugedomains.com")


def _norm_tokens(s: str) -> set:
    """Lowercase word set with punctuation and generic filler removed."""
    import re as _re
    stop = {"the", "and", "a", "of", "restaurant", "cafe", "coffee", "bar",
            "grill", "kitchen", "llc", "inc", "co"}
    # Drop apostrophes first so "Sam's" is one token, not "sam" + "s".
    flat = (s or "").lower().replace("'", "").replace("\u2019", "")
    words = _re.findall(r"[a-z0-9]+", flat)
    return {w for w in words if w not in stop}


def name_matches(queried: str, returned: str, threshold: float = 0.6) -> bool:
    """Is the place the API returned actually the business we asked about?

    Google's text search always returns *something*. Without this check a
    wrong match imports a wrong website (or a wrong absence of one), which is
    exactly how leads were mislabelled as having no site.
    """
    a, b = _norm_tokens(queried), _norm_tokens(returned)
    if not a or not b:
        return False
    return len(a & b) / len(min(a, b, key=len)) >= threshold


# A site that refuses automated clients is not the same as a site that is gone.
# Guessing "no website" from a bot block is exactly how a business with a
# perfectly good site gets told it has none.
BLOCKED_CODES = {401, 403, 405, 406, 429, 503}


def url_liveness(url: str, timeout: int = 8) -> str:
    """live | dead | unknown

    dead    - the page is genuinely gone (404/410, DNS failure, refused) or the
              domain is a parking page. Safe to treat as "no real website".
    unknown - the check was refused or timed out. We cannot tell, so we do not
              get to claim the business has no website.
    """
    if not url:
        return "dead"
    low = url.lower()
    if any(h in low for h in PARKED_HOSTS):
        return "dead"
    req = urllib.request.Request(url, method="GET", headers={
        "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            final = (r.geturl() or "").lower()
            if any(h in final for h in PARKED_HOSTS):
                return "dead"
            return "live" if r.status < 400 else "unknown"
    except urllib.error.HTTPError as e:
        if e.code in BLOCKED_CODES:
            return "unknown"
        return "dead" if e.code in (404, 410) else "unknown"
    except urllib.error.URLError as e:
        # DNS failure / connection refused = really gone; timeouts = can't tell.
        reason = str(getattr(e, "reason", "")).lower()
        if "name or service not known" in reason or "nodename nor servname" in reason \
           or "connection refused" in reason:
            return "dead"
        return "unknown"
    except Exception:
        return "unknown"


def url_is_live(url: str, timeout: int = 8) -> bool:
    """Back-compat boolean. Prefer url_liveness() — this collapses
    'cannot tell' into False."""
    return url_liveness(url, timeout) == "live"


def _hostname(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlparse(raw if "://" in raw else f"https://{raw}")
    return (parsed.hostname or "").lower()


def _host_is(host: str, needles) -> bool:
    for needle in needles:
        n = needle.lower().lstrip(".")
        if host == n or host.endswith("." + n):
            return True
    return False


def classify_website(url: str, *, source_answered: bool = True) -> str:
    """has_site | social_only | none | unknown

    `none` is a CLAIM that the business has no website, so it is only returned
    when a lookup actually answered. If nothing authoritative was consulted,
    the honest answer is `unknown` — and unknown is never pitched.
    """
    if not url:
        return "none" if source_answered else "unknown"
    host = _hostname(url)
    if _host_is(host, OWN_SITE_HOSTS):
        return "has_site"
    if _host_is(host, SOCIAL_HOSTS) or host == "m.me":
        return "social_only"
    # Legacy path-only markers (blank Wix) still count as not a real site.
    low = url.lower()
    if "wixsite.com/blank" in low:
        return "social_only"
    return "has_site"


def hours_from_descriptions(descriptions) -> list:
    """Turn Google weekdayDescriptions into (day, hours) rows.

    Invents nothing: empty or unparseable input → []. Consecutive days with
    the same hours are collapsed (Mon – Sat) so the table stays readable.
    """
    rows = []
    for line in descriptions or []:
        line = (line or "").strip()
        if not line or ":" not in line:
            continue
        day, _, rest = line.partition(":")
        day, rest = day.strip(), rest.strip()
        if day and rest:
            rows.append((day, rest))
    if not rows:
        return []
    groups = []
    start, prev_time = rows[0][0], rows[0][1]
    last = start
    for day, time in rows[1:]:
        if time == prev_time:
            last = day
            continue
        groups.append((_day_span(start, last), prev_time))
        start, last, prev_time = day, day, time
    groups.append((_day_span(start, last), prev_time))
    return groups


def _day_span(start: str, end: str) -> str:
    if start == end:
        return start
    short = lambda d: (d[:3] if len(d) > 3 else d)
    return f"{short(start)} – {short(end)}"


def types_from_place(place: dict) -> list:
    """primaryType + display name + types, de-duplicated, order kept."""
    out = []
    if place.get("primaryType"):
        out.append(str(place["primaryType"]))
    disp = ((place.get("primaryTypeDisplayName") or {}).get("text") or "")
    if disp:
        out.append(disp)
    for t in place.get("types") or []:
        if t:
            out.append(str(t))
    seen, uniq = set(), []
    for t in out:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            uniq.append(t)
    return uniq


_ENRICH_CACHE: dict = {}

# Website checks keep the 20s default. Demo rebuild uses a short timeout so a
# slow Places call cannot hang /demo/{token}.
_PLACE_FIELD_MASK = (
    "places.websiteUri,places.nationalPhoneNumber,places.rating,"
    "places.displayName,places.regularOpeningHours,places.primaryType,"
    "places.types,places.primaryTypeDisplayName,places.googleMapsLinks"
)


def google_enrich(name: str, address: str, timeout: int = 20,
                  check_liveness: bool = True) -> dict:
    """Google Places lookup for one business → {phone, website, website_status,
    rating, hours, types}. LocationIQ/OSM almost never carries phone/website
    for small shops, so the scanner leans on Google for real contact data.
    Returns empty dict on no key / no match / failure — caller keeps whatever
    LocationIQ gave it. Hours are omitted (not invented) when Google has none.
    """
    if not GOOGLE_PLACES_API_KEY:
        return {}
    cache_key = (name.lower().strip(), (address or "").lower().strip(),
                 int(timeout), bool(check_liveness))
    cached = _ENRICH_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached)
    if not db.consume_daily_budget("google_places", GOOGLE_PLACES_DAILY_BUDGET):
        print("    ! Google Places daily budget exhausted")
        return {}
    body = json.dumps({
        "textQuery": f"{name}, {address}",
        "maxResultCount": 1,
    }).encode()
    req = urllib.request.Request(GOOGLE_SEARCH_URL, body, {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": GOOGLE_PLACES_API_KEY,
        "X-Goog-FieldMask": _PLACE_FIELD_MASK,
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except Exception as e:
        print(f"    ! Google enrich failed: {e}")
        return {}
    places = data.get("places") or []
    if not places:
        # Google answered and knows of no such business. That is not evidence
        # about a website either way.
        return {}
    p = places[0]
    returned_name = ((p.get("displayName") or {}).get("text")) or ""
    if returned_name and not name_matches(name, returned_name):
        print(f"    ~ Google returned '{returned_name}' for '{name}' — treating as no match")
        return {}
    website = p.get("websiteUri", "") or ""
    status = classify_website(website, source_answered=True)
    if website and status == "has_site" and check_liveness:
        live = url_liveness(website)
        if live == "dead":
            print(f"    ~ {name}: listed site {website} is dead/parked")
            website, status = "", "none"
        elif live == "unknown":
            # The site exists on paper but refused our check. Do not pitch.
            print(f"    ~ {name}: {website} could not be verified — leaving unknown")
            status = "unknown"
    hours = hours_from_descriptions(
        ((p.get("regularOpeningHours") or {}).get("weekdayDescriptions")) or [])
    maps = p.get("googleMapsLinks") or {}
    result = {"phone": p.get("nationalPhoneNumber", "") or "",
              "website": website,
              "website_status": status,
              "rating": p.get("rating"),
              "hours": hours,
              "types": types_from_place(p),
              "maps_links": maps}
    _ENRICH_CACHE[cache_key] = result
    return dict(result)


def verify_website(name: str, address: str) -> str:
    """Back-compat wrapper: returns a real site URL, or "" otherwise.

    Prefer check_website() — this collapses "confirmed no site" and "could not
    tell" into the same empty string, which is what caused leads with websites
    to be pitched as having none.
    """
    status, url = check_website(name, address)
    return url if status == "has_site" else ""



# --- deep website check ------------------------------------------------------
# One Google answer matched by name alone mislabelled a third of the first 99
# leads (chains with sites, closed shops) as "no website". This asks harder.
_DEEP_FIELDS = ("places.displayName,places.formattedAddress,places.websiteUri,"
                "places.nationalPhoneNumber,places.businessStatus")
_BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
PARKED_WORDS = ("domain is for sale", "buy this domain", "this domain may be for sale",
                "domain parking", "parked free", "is parked", "hugedomains", "sedo.com")
_DOMAIN_STOP = {"llc", "inc", "co", "the", "and", "ltd", "corp"}


def _digits(s) -> str:
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else ""


def _places_top5(name: str, where: str) -> list:
    """Top five Google listings for a business. Raises on HTTP/quota errors."""
    if not GOOGLE_PLACES_API_KEY or not db.consume_daily_budget(
            "google_places", GOOGLE_PLACES_DAILY_BUDGET):
        raise RuntimeError("google budget exhausted or no key")
    body = json.dumps({"textQuery": f"{name}, {where}", "maxResultCount": 5}).encode()
    req = urllib.request.Request(GOOGLE_SEARCH_URL, data=body, headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": GOOGLE_PLACES_API_KEY,
        "X-Goog-FieldMask": _DEEP_FIELDS})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("places") or []


def pick_place(lead: dict, places: list):
    """(place, how) for the listing that is this business, else (None, '')."""
    phone = _digits(lead["phone"])
    if phone:
        for p in places:
            if _digits(p.get("nationalPhoneNumber")) == phone:
                return p, "phone"
    state = (CITIES.get(lead["city"]) or {}).get("state", "")
    for p in places:
        shown = (p.get("displayName") or {}).get("text", "")
        addr = p.get("formattedAddress", "")
        if name_matches(lead["name"], shown) and (not state or f", {state} " in addr + " "):
            return p, "name"
    return None, ""


def domain_guesses(name: str, city: str) -> list:
    flat = (name or "").lower().replace("'", "").replace("\u2019", "").replace("&", " and ")
    words = [w for w in re.findall(r"[a-z0-9]+", flat) if w not in _DOMAIN_STOP]
    base = "".join(words)
    if len(base) < 5:
        return []
    out = [f"{base}.com", f"{base}.net"]
    city = re.sub(r"[^a-z]", "", (city or "").lower())
    if city and city not in base:
        out.insert(1, f"{base}{city}.com")
    return out


def _fetch_page(url: str):
    """(final_url, html) or (None, reason)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.geturl(), r.read(400_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return None, f"http {e.code}"
    except Exception as e:  # DNS, TLS, timeout
        return None, type(e).__name__


def page_is_theirs(lead: dict, html: str) -> str:
    """'phone' | 'name+city' | ''"""
    phone = _digits(lead["phone"])
    if phone:
        for m in re.finditer(r"\(?\d{3}\)?[\s.\-]{0,2}\d{3}[\s.\-]{0,2}\d{4}", html):
            if _digits(m.group(0)) == phone:
                return "phone"
    title = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.S | re.I)
    city = (CITIES.get(lead["city"]) or {}).get("name", "")
    if title and city and city.lower() in html.lower() and name_matches(lead["name"], title.group(1), 1.0):
        return "name+city"
    return ""


def check_domains(lead: dict) -> dict:
    """{'verdict': 'has_site'|'unknown'|'', 'url':..., 'why':...}"""
    blocked = ""
    for host in domain_guesses(lead["name"], lead["city"]):
        try:
            socket.getaddrinfo(host, 443)
        except (OSError, UnicodeError):  # UnicodeError: a long name makes a label over 63 chars
            continue
        final, html = _fetch_page(f"https://{host}")
        if final is None:
            final, html = _fetch_page(f"http://{host}")
        if final is None:
            # Resolves but will not talk to us. A name this specific that is
            # registered and serving something is a reason not to pitch.
            if html.startswith("http 4") or html.startswith("http 5"):
                blocked = blocked or host
            continue
        low = html.lower()
        if any(h in final.lower() for h in PARKED_HOSTS) or any(w in low for w in PARKED_WORDS):
            continue
        how = page_is_theirs(lead, html)
        if how:
            return {"verdict": "has_site", "url": final, "why": f"own domain, {how} on page"}
    if blocked:
        return {"verdict": "unknown", "url": f"https://{blocked}", "why": "domain exists but refused the check"}
    return {"verdict": "", "url": "", "why": ""}


def deep_check(lead: dict) -> dict:
    """Does this business already have a website, or is it gone?

    lead: {id, name, phone, address, city, status, website_status}
    Returns the lead's id/name plus verdict, url, why. Verdicts:
      has_site | social_only | closed | none | unknown | unchecked
    `none` needs a matched Google listing with no site AND no own domain.
    `unchecked` means Google could not be asked (quota): nothing was learned.
    """
    out = {"id": lead["id"], "name": lead["name"], "city": lead["city"],
           "was": [lead["status"], lead["website_status"]]}
    where = lead["address"] or ", ".join(
        x for x in ((CITIES.get(lead["city"]) or {}).get("name"),
                    (CITIES.get(lead["city"]) or {}).get("state")) if x)
    try:
        place, how = pick_place(lead, _places_top5(lead["name"], where))
    except Exception as e:
        d = check_domains(lead)
        if d["verdict"] == "has_site":
            out.update(verdict="has_site", url=d["url"], why=d["why"])
        else:
            out.update(verdict="unchecked", url="", why=f"google not asked ({type(e).__name__})")
        return out

    g_verdict, g_url, g_why = "", "", "google: no listing matched"
    if place:
        shown = (place.get("displayName") or {}).get("text", "")
        g_url = place.get("websiteUri", "") or ""
        if place.get("businessStatus") == "CLOSED_PERMANENTLY":
            out.update(verdict="closed", url="", why=f"google ({how} match '{shown}'): permanently closed")
            return out
        g_verdict = classify_website(g_url, source_answered=True)
        g_why = f"google ({how} match '{shown}')"
        if g_verdict == "has_site":
            live = url_liveness(g_url)
            if live == "dead":
                g_verdict, g_why = "none", g_why + ": listed site is dead"
            elif live == "unknown":
                g_verdict, g_why = "unknown", g_why + ": listed site refused the check"
        if g_verdict == "has_site":
            out.update(verdict="has_site", url=g_url, why=g_why)
            return out

    d = check_domains(lead)
    if d["verdict"] == "has_site":
        out.update(verdict="has_site", url=d["url"], why=d["why"])
    elif g_verdict == "unknown" or d["verdict"] == "unknown" or not place:
        out.update(verdict="unknown", url=d["url"] or g_url, why=d["why"] or g_why)
    else:
        out.update(verdict=g_verdict, url=g_url, why=g_why + ", no own domain found")
    return out


def check_website(name: str, address: str, phone: str = "", city: str = "") -> tuple:
    """Authoritative check for one business, used before any pitch.

    Returns (status, url): has_site | social_only | none | unknown | closed.
    Only `none` and `social_only` are safe to pitch. `unknown` means the check
    could not answer; `closed` means Google lists it as permanently closed.
    """
    r = deep_check({"id": 0, "name": name, "phone": phone, "address": address,
                    "city": city, "status": "", "website_status": ""})
    return ("unknown" if r["verdict"] == "unchecked" else r["verdict"], r["url"])


# Our category -> Google place type. Categories without one are not scanned.
GOOGLE_TYPE = {
    "restaurant": "restaurant", "cafe": "cafe", "bakery": "bakery", "barber": "barber_shop",
    "salon": "beauty_salon", "auto": "car_repair", "gym": "gym", "florist": "florist",
    "dentist": "dentist", "lawyer": "lawyer", "plumber": "plumber", "electrician": "electrician",
    "roofer": "roofing_contractor", "locksmith": "locksmith", "jewelry": "jewelry_store",
    "veterinary": "veterinary_care", "dry_cleaning": "laundry",
    "accountant": "accounting", "estate_agent": "real_estate_agency",
}  # Each value was accepted by Google's Nearby API on 2026-12-17; optician has no Google type, so it is not scanned.
_NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
_NEARBY_FIELDS = ("places.id,places.displayName,places.formattedAddress,places.websiteUri,"
                  "places.nationalPhoneNumber,places.rating,places.businessStatus")


def _places_nearby(lat: float, lon: float, gtype: str, radius: int = 2000) -> list:
    """Up to 20 Google listings of one type near a point, with phone and website."""
    if not GOOGLE_PLACES_API_KEY:
        print("  ! GOOGLE_PLACES_API_KEY not set - cannot scan")
        return []
    if not db.consume_daily_budget("google_nearby", GOOGLE_NEARBY_DAILY_BUDGET):
        print("    ! Google discovery budget exhausted for today")
        return []
    body = json.dumps({
        "includedTypes": [gtype], "maxResultCount": 20, "rankPreference": "DISTANCE",
        "locationRestriction": {"circle": {"center": {"latitude": lat, "longitude": lon},
                                          "radius": float(radius)}},
    }).encode()
    req = urllib.request.Request(_NEARBY_URL, data=body, headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": GOOGLE_PLACES_API_KEY,
        "X-Goog-FieldMask": _NEARBY_FIELDS})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r).get("places") or []
    except urllib.error.HTTPError as e:
        print(f"    ! Google Places {e.code}: {e.read().decode()[:200]}")
    except Exception as e:
        print(f"    ! Google Places request failed: {e}")
    return []


def _already_known(name: str, city: str, phone: str) -> bool:
    """Same business already in the table under another id (older leads came from OSM)."""
    d = _digits(phone)
    with db.conn() as c:
        if d and any(_digits(ph) == d for (ph,) in c.execute(
                "SELECT phone FROM leads WHERE phone LIKE ?", ("%" + d[-4:],)).fetchall()):
            return True
        return c.execute("SELECT 1 FROM leads WHERE lower(name) = lower(?) AND city = ? LIMIT 1",
                         (name, city)).fetchone() is not None


def scan_area(area_name: str, city: str = "houston", category: str = "restaurant",
              max_results: int = 20) -> int:
    """Find businesses of one category near one area that Google lists without a
    real website. Returns the count of new leads.

    New leads are stored as website_status 'unknown': a missing Google website
    field is not proof (about 1 in 7 had their own site anyway), so the daily
    verification (check_website / deep_check) must clear them before they reach
    the call list or any outreach.
    """
    gtype = GOOGLE_TYPE.get(category)
    coords = get_city(city)["areas"].get(area_name)
    if not gtype or not coords:
        print(f"    {area_name} / {category}: nothing to scan")
        return 0
    import random
    # One call returns at most 20 places, so jitter the centre: repeat runs cover new ground.
    lat = coords[0] + random.uniform(-0.012, 0.012)
    lon = coords[1] + random.uniform(-0.012, 0.012)
    places = _places_nearby(lat, lon, gtype)[:max(1, min(max_results, 20))]
    print(f"    {area_name} / {category}: {len(places)} listings", end="")

    new = 0
    for p in places:
        name = ((p.get("displayName") or {}).get("text") or "").strip()
        phone = (p.get("nationalPhoneNumber") or "").strip()
        website = (p.get("websiteUri") or "").strip()
        if not name or not _digits(phone) or p.get("businessStatus") not in (None, "OPERATIONAL"):
            continue  # no phone = nobody to call; closed = nobody to pitch
        if config_is_chain(name):
            continue
        if website and classify_website(website) == "has_site":
            continue  # Google already shows their real site
        if _already_known(name, city, phone):
            continue
        # Free guess at their own domain before we spend a lead on them.
        found = check_domains({"name": name, "city": city, "phone": phone})
        if found.get("verdict") == "has_site":
            continue
        address = p.get("formattedAddress", "")
        bid = db.upsert_business(
            google_place_id=f"google/{p.get('id')}", name=name, phone=phone, email="",
            address=address, city=city, area=area_name, category=category,
            rating=p.get("rating"), review_count=None, website=website,
            website_status="unknown")
        if bid is None:
            continue
        db.create_lead(bid, name=name, phone=phone, email="", address=address, city=city,
                       area=area_name, category=category, rating=p.get("rating"),
                       website_status="unknown")
        new += 1
    print(f" -> {new} new")
    return new


def scan_city(city_key: str, categories=None, max_areas: int = 8) -> int:
    """Scan several areas x categories for one city. Returns total new leads."""
    city_key = (city_key or "houston").lower()
    if city_key not in CITIES:
        print(f"unknown city: {city_key}")
        return 0
    categories = categories or DEFAULT_CATEGORIES
    city = CITIES[city_key]
    areas = list(city["areas"])[:max_areas]

    print(f"\n=== {city['name']}, {city['state']} — {len(areas)} areas x {len(categories)} categories ===")
    total = 0
    for area in areas:
        for cat in categories:
            total += scan_area(area, city=city_key, category=cat)
            time.sleep(1.0)  # stay under LocationIQ's free-tier 2 req/s, 60 req/min cap
    print(f"=== {city['name']}: {total} new leads ===")
    return total


def daily_scan_sample(
    budget: int = 12, cities=None, categories=None, max_results: int = 20
) -> int:
    """Scan a random slice of the full (city, area, category) space instead of
    the whole thing — a full sweep is thousands of LocationIQ calls, way past
    what one scheduled run should do. google_place_id is UNIQUE, so re-rolling
    a combo already scanned before just costs a wasted call, not a duplicate
    lead — safe to pick randomly each run rather than track a cursor."""
    import random
    cities = cities or DEFAULT_CITIES
    categories = categories or DEFAULT_CATEGORIES

    # Only categories Google can search; the rest would burn a slot and find nothing.
    combos = [(city, area, cat) for city in cities if city in CITIES
              for area in CITIES[city]["areas"] for cat in categories if cat in GOOGLE_TYPE]
    random.shuffle(combos)

    total = 0
    for city, area, cat in combos[:budget]:
        total += scan_area(
            area, city=city, category=cat, max_results=max(1, min(max_results, 50)))
        time.sleep(1.0)
    print(f"=== daily sample: {total} new leads from {min(budget, len(combos))} areas ===")
    return total


def scan_multiple(cities=None, categories=None, max_areas_per_city: int = 5) -> int:
    cities = cities or DEFAULT_CITIES
    total = 0
    for ck in cities:
        total += scan_city(ck, categories=categories, max_areas=max_areas_per_city)
    print(f"\nTOTAL new leads: {total}")
    return total


def main():
    ap = argparse.ArgumentParser(description="Scan for businesses without real websites")
    ap.add_argument("--city", help="city key, e.g. houston")
    ap.add_argument("--all", action="store_true", help="scan the default city set")
    ap.add_argument("--category", action="append", help="repeatable; defaults to config set")
    ap.add_argument("--areas", type=int, default=8, help="max areas per city")
    ap.add_argument("--selftest", action="store_true",
                    help="verify google_enrich returns contact data, then exit")
    args = ap.parse_args()

    if args.selftest:
        r = google_enrich("Uchi", "904 Westheimer Road, Houston TX")
        assert r.get("phone"), f"expected a phone from Google, got: {r}"
        print("OK google_enrich ->", r["website"], r["phone"])
        return

    db.init_db()
    cats = args.category or DEFAULT_CATEGORIES

    if args.all:
        scan_multiple(categories=cats, max_areas_per_city=args.areas)
    elif args.city:
        scan_city(args.city, categories=cats, max_areas=args.areas)
    else:
        ap.print_help()
        print("\ncities:", ", ".join(CITIES))
        print("categories:", ", ".join(BUSINESS_CATEGORIES))
        return

    print(json.dumps(db.get_stats(), indent=2, default=str))


if __name__ == "__main__":
    main()
