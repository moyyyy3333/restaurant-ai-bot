"""
Shared finish for demo sites: the theme-independent CSS layer, the emblem,
the call band and the claim section. generator.py uses it for new sites;
restyle() applies the same finish to demo HTML that is already saved, without
touching the business's own content (real menus, hours, copy).
"""

import html
import re
import zlib

from config import BUILD_PRICE_USD, CARE_MONTHLY_USD, CARE_YEARLY_USD

_STOP = {"the", "a", "an", "and", "of", "la", "el", "los", "las"}

# Lucide-style 24px stroke icons, one per kind of business.
_ICONS = {
    "food": '<path d="M7 3v8M5 3v4a2 2 0 0 0 4 0V3M7 11v10M17 3c-1.8 1.6-2.6 3.7-2.6 6.2V13H17M17 3v18"/>',
    "cup": '<path d="M5 8h11v5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5V8ZM16 9h1.5a2.5 2.5 0 0 1 0 5H16M7 21h8M9 3v2M12 3v2"/>',
    "chair": '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8 7.5 20 18M8 16.5 20 6"/>',
    "trade": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    "care": '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    "office": '<path d="M4 8h16v11H4zM9 8V5h6v3M4 13h16"/>',
    "shop": '<path d="M5 8h14l-1 12H6L5 8ZM9 8V6a3 3 0 0 1 6 0v2"/>',
}
_ICON_FOR = {
    "restaurant": "food", "cafe": "cup", "bakery": "cup",
    "barber": "chair", "salon": "chair", "tattoo": "chair",
    "dentist": "care", "veterinary": "care", "optician": "care",
    "lawyer": "office", "accountant": "office", "insurance": "office", "estate_agent": "office",
    "plumber": "trade", "electrician": "trade", "roofer": "trade", "locksmith": "trade",
    "hvac": "trade", "pool": "trade", "lawn": "trade", "auto": "trade", "hardware": "trade",
}


def monogram(name: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", re.sub(r"['’]", "", name or ""))
             if w.lower() not in _STOP]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    if words:
        return words[0][:2].upper()
    return (name or "·")[:1].upper()


def icon(category: str) -> str:
    body = _ICONS[_ICON_FOR.get(category, "shop")]
    return ('<svg class="ico" viewBox="0 0 24 24" width="20" height="20" fill="none" '
            'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{body}</svg>')


def emblem_html(name: str, label_s: str, city_s: str, category: str) -> str:
    """label_s / city_s are already HTML-escaped."""
    city = f'<span class="emblem-c">{city_s}</span>' if city_s else ""
    return (f'<div class="emblem" aria-hidden="true">'
            f'<div class="mono">{html.escape(monogram(name))}</div>'
            f'<span class="emblem-l">{icon(category)}{label_s}</span>{city}</div>')


def callband_html(tel: str, phone_s: str) -> str:
    if not tel:
        return ""
    return (f'<section class="callband"><div class="wrap">'
            f'<div><p class="kicker">Talk to a person</p>'
            f'<h2>Questions? Call us.</h2></div>'
            f'<a class="btn" href="tel:{tel}">{phone_s}</a>'
            f'</div></section>')


# Sample photography, so a preview looks like the finished site instead of a
# wireframe. Free-licence stock (Unsplash), labelled as sample on the page and
# never presented as the business's own. Kinds without a set get no photos.
_PHOTO_URL = "https://images.unsplash.com/photo-{}?w={}&q=70&auto=format&fit=crop"
_PHOTOS = {
    "food": ["1517248135467-4c7edcad34c4", "1414235077428-338989a2e8c0",
             "1504674900247-0877df9cc836", "1555396273-367ea4eb4db5"],
    "cup": ["1554118811-1e0d58224f24", "1495474472287-4d71bcdd2085",
            "1555507036-ab1f4038808a", "1509042239860-f550ce710b93",
            "1501339847302-ac426a4a7cbb"],
    "trade": ["1621905251189-08b45d6a269e", "1530124566582-a618bc2615dc",
              "1504328345606-18bbc8c9d7d1", "1504148455328-c376907d081c",
              "1581244277943-fe4a9c777189"],
    "chair": ["1560066984-138dadb4c035", "1522337360788-8b13dee7a37e",
              "1503951914875-452162b0f3f1", "1540555700478-4be289fbecef"],
    # Per-category sets win over the kind's set; an empty list means none fit.
    "plumber": ["1542013936693-884638332954", "1607472586893-edb57bdc0e39",
                "1620626011761-996317b8d101", "1585704032915-c3400ca199e7"],
    "tattoo": [],
}


def _photos(name: str, category: str) -> list:
    """One hero photo then three gallery photos, rotated per business so
    neighbouring demos do not open on the same picture."""
    ids = _PHOTOS.get(category, _PHOTOS.get(_ICON_FOR.get(category, "shop")))
    if not ids:
        return []
    start = zlib.crc32((name or "").encode()) % len(ids)
    return [ids[(start + i) % len(ids)] for i in range(4)]


def hero_photo_html(name: str, category: str) -> str:
    ids = _photos(name, category)
    if not ids:
        return ""
    # The page's largest image: high priority, never lazy.
    return (f'<div class="hero-photo" aria-hidden="true"><img src="{_PHOTO_URL.format(ids[0], 1600)}" '
            f'alt="" fetchpriority="high" width="1600" height="1067"></div>')


def gallery_html(name: str, category: str) -> str:
    ids = _photos(name, category)
    if not ids:
        return ""
    shots = "".join(
        f'<img src="{_PHOTO_URL.format(i, 900)}" alt="Sample photo" loading="lazy" '
        f'width="900" height="600">' for i in ids[1:])
    return (f'<section class="gallery" aria-label="Photos"><div class="wrap">'
            f'<div class="shots">{shots}</div>'
            f'<p class="gallery-note">Sample photos — we swap in your own when you claim it.</p>'
            f'</div></section>')


def claim_html(name_s: str) -> str:
    """name_s is already HTML-escaped."""
    p = BUILD_PRICE_USD
    return f"""<section id="claim"><div class="wrap claim-grid">
  <div>
  <p class="kicker">Make it real</p>
  <hr class="hairline">
  <h2>Want this live on your domain?</h2>
  <p><strong>${p}</strong> one-time — we finish your menu, hours, and photos.</p>
  <p><strong>Care ${CARE_MONTHLY_USD}/mo</strong> (or <strong>${CARE_YEARLY_USD}/yr</strong>) —
     hosting, SSL, monitoring, and small menu/hours tweaks so it stays live.</p>
  <p class="price">${p} builds it. Care keeps it live.</p>
  <div class="claim-actions">
    <a class="btn" href="/claim/start?care=none">Claim this site — ${p}</a>
    <a class="btn ghost" href="/claim/start?care=monthly">Care ${CARE_MONTHLY_USD}/mo</a>
    <a class="btn ghost" href="/claim/start?care=yearly">Care ${CARE_YEARLY_USD}/yr</a>
  </div>
  <p>This sample was built for {name_s} at no cost, and nothing is published.
     Reply to the email that brought you here. Every email has a one-click opt-out.</p>
  </div>
  <ul class="claim-list">
    <li><b>Your real details</b><span>We finish your menu or services, hours, and photos.</span></li>
    <li><b>Your own domain</b><span>The site goes live at your address, not ours.</span></li>
    <li><b>Works on every phone</b><span>Tap-to-call button and a map to your door.</span></li>
    <li><b>Kept running with Care</b><span>Hosting, SSL, monitoring, and small tweaks.</span></li>
  </ul>
</div></section>"""


# Theme-independent: every colour comes from the page's own CSS variables,
# so the same block finishes any saved demo regardless of its theme.
POLISH_CSS = """
p{text-wrap:pretty}
.facts dt,.kicker{font-size:.6875rem}
.sub,.note,footer{font-size:.78rem}
.emblem{position:relative;display:grid;justify-items:center;gap:.55rem;text-align:center;
  padding:clamp(1.6rem,3vw,2.4rem) 1.4rem;border-radius:var(--rc);
  border:1px solid color-mix(in srgb,var(--accent) 38%,transparent);
  background:
    radial-gradient(120% 90% at 50% 0%, color-mix(in srgb,var(--accent) 16%,transparent), transparent 70%),
    color-mix(in srgb,currentColor 4%,transparent)}
.emblem .mono{width:clamp(110px,14vw,150px);height:clamp(110px,14vw,150px);
  font-size:clamp(2.2rem,1.6rem + 2vw,3.2rem);border-width:2px;
  box-shadow:0 0 0 8px color-mix(in srgb,var(--accent) 10%,transparent),
  0 0 0 9px color-mix(in srgb,var(--accent) 30%,transparent)}
.emblem-l{display:inline-flex;align-items:center;gap:.5rem;font-size:.75rem;letter-spacing:.22em;
  text-transform:uppercase;color:var(--accent);font-weight:650;margin-top:.6rem}
.emblem-l .ico{flex:none}
.emblem-c{font-family:var(--display);font-size:var(--step-1);opacity:.85}
.hero::after{content:"";position:absolute;inset:auto -10% -40% auto;width:min(620px,70vw);aspect-ratio:1;
  border-radius:50%;pointer-events:none;z-index:0;
  background:radial-gradient(closest-side, color-mix(in srgb,var(--accent) 14%,transparent), transparent)}
.hero .wrap{position:relative;z-index:1}
.family-trade .hero{background:
    linear-gradient(color-mix(in srgb,var(--on-hero) 5%,transparent) 1px, transparent 1px) 0 0/40px 40px,
    linear-gradient(90deg, color-mix(in srgb,var(--on-hero) 5%,transparent) 1px, transparent 1px) 0 0/40px 40px,
    var(--hero)}
.hero .actions .btn{min-height:52px;padding-inline:1.5em}
.hero .actions .btn:first-child{box-shadow:0 10px 30px -10px color-mix(in srgb,var(--accent) 70%,transparent)}
.btn{transition:filter .15s ease,translate .15s ease,scale .15s ease}
nav a{display:inline-flex;align-items:center;min-height:44px}
.wrap{width:min(1200px,calc(100% - clamp(32px,6vw,64px)))}
.btn:hover{translate:0 -1px}
.kicker{display:flex;align-items:center;gap:.6rem}
.kicker::before{content:"";width:1.6rem;height:2px;background:var(--accent);flex:none}
.sec-h{border-bottom:0;padding-bottom:0}
.sec-h h2{position:relative;padding-bottom:.9rem}
.menu .item,.rule-item,.num-item,.board-row{transition:background-color .2s ease}
.menu .item{padding:.9rem 1rem;margin:-.9rem -1rem;border-radius:var(--rc)}
.menu .item:hover,.num-item:hover{background:color-mix(in srgb,var(--accent) 7%,transparent)}
.menu .item h3,.num-item h3{text-wrap:balance}
#visit{background:color-mix(in srgb,var(--accent) 5%,var(--surface))}
.panel{box-shadow:0 1px 0 var(--line),0 18px 40px -28px color-mix(in srgb,var(--ink) 40%,transparent)}
.map{box-shadow:0 18px 40px -28px color-mix(in srgb,var(--ink) 40%,transparent);height:340px}
.callband{background:var(--accent);color:var(--ink);padding-block:clamp(2rem,4.5vw,3.2rem)}
.callband .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:1.2rem}
.callband .kicker{color:var(--ink);opacity:.7}
.callband .kicker::before{background:var(--ink)}
.callband h2{font-size:var(--step-2)}
.callband .btn{background:var(--ink);color:var(--surface);min-height:56px;padding-inline:1.6em;
  font-size:var(--step-1);font-variant-numeric:tabular-nums}
#claim{position:relative;overflow:hidden;background:var(--ink);color:var(--surface)}
#claim h2{color:var(--surface);max-width:16ch;font-size:var(--step-2)}
#claim p{opacity:.86;max-width:52ch;margin-top:1rem}
#claim .price{opacity:1;font-weight:650;margin-top:1.5rem;font-size:var(--step-1)}
#claim .claim-actions{display:flex;flex-wrap:wrap;gap:.7rem;margin-top:1.4rem}
#claim .claim-actions .btn{background:var(--accent);color:var(--ink)}
#claim .claim-actions .btn.ghost{background:transparent;color:var(--surface);
  border-color:color-mix(in srgb,var(--surface) 35%,transparent)}
#claim::before{content:"";position:absolute;inset:-30% auto auto -10%;width:min(560px,70vw);aspect-ratio:1;
  border-radius:50%;pointer-events:none;
  background:radial-gradient(closest-side, color-mix(in srgb,var(--accent) 18%,transparent), transparent)}
#claim .wrap{position:relative}
.claim-grid{display:grid;gap:var(--gap);align-items:center}
@media(min-width:900px){.claim-grid{grid-template-columns:1.15fr .85fr}}
.claim-list{list-style:none;display:grid;gap:.9rem;padding:clamp(1.4rem,3vw,2.2rem);border-radius:var(--rc);
  border:1px solid color-mix(in srgb,var(--surface) 18%,transparent);
  background:color-mix(in srgb,var(--surface) 6%,transparent)}
.claim-list li{display:grid;grid-template-columns:1.6rem 1fr;column-gap:.8rem;align-items:start}
.claim-list li::before{content:"✓";grid-row:span 2;display:grid;place-items:center;width:1.6rem;height:1.6rem;
  border-radius:50%;background:var(--accent);color:var(--ink);font-weight:700;font-size:.85rem}
.claim-list b{font-weight:650}
.claim-list span{grid-column:2;opacity:.75;font-size:var(--step--1)}
footer{align-items:center}
@media (prefers-reduced-motion:no-preference){
  @keyframes hero-in{from{opacity:0;translate:0 16px}}
  .hero .wrap > div:first-child > *,.hero .wrap > :not(div:first-child){animation:hero-in .6s ease-out backwards}
  .hero .wrap > div:first-child > :nth-child(2){animation-delay:60ms}
  .hero .wrap > div:first-child > :nth-child(3){animation-delay:120ms}
  .hero .wrap > div:first-child > :nth-child(4){animation-delay:180ms}
  .hero .wrap > div:first-child > :nth-child(5){animation-delay:240ms}
  .hero .wrap > div:first-child > :nth-child(n+6){animation-delay:300ms}
  .hero .wrap > :not(div:first-child){animation-delay:360ms}
  .btn:hover{scale:1.02}
  .panel,.emblem,.claim-list{transition:scale .25s ease-out}
  .panel:hover,.claim-list:hover{scale:1.01}
  @supports ((animation-timeline: view()) and (animation-range: entry)){
    @keyframes rise{from{opacity:0;translate:0 24px}}
    main section .wrap > *{animation:rise auto linear backwards;animation-timeline:view();
      animation-range:entry 0% entry 60%}
  }
}
@media print{.callband{display:none!important}}
"""

# Component conventions per kind of business, borrowed from well-known design
# systems (rounded warm cards / crisp layered depth / bold pills). Only shape,
# depth and weight change — every colour and font stays the business's own.
_WARM = [c for c, k in _ICON_FOR.items() if k in ("food", "cup", "chair")]
_CRISP = [c for c, k in _ICON_FOR.items() if k in ("care", "office")]
_BOLD = [c for c, k in _ICON_FOR.items() if k == "trade"]


def _sel(cats):
    return "body:is(" + ",".join(f'[data-category="{c}"]' for c in cats) + ")"


_SYSTEMS_CSS = """
/* warm: soft 20px cards, three-layer natural shadow */
WARM{--rc:20px;--rb:10px;
  --lift:0 0 0 1px color-mix(in srgb,var(--ink) 3%,transparent),0 2px 6px color-mix(in srgb,var(--ink) 5%,transparent),0 4px 8px color-mix(in srgb,var(--ink) 10%,transparent)}
WARM .menu .item:hover{box-shadow:var(--lift);background:var(--paper)}
/* crisp: tight radii, deep tinted shadow that stays under the card, light headings */
CRISP{--rc:8px;--rb:6px;
  --lift:0 30px 45px -30px color-mix(in srgb,var(--accent) 35%,transparent),0 18px 36px -18px color-mix(in srgb,var(--ink) 14%,transparent)}
CRISP :is(h1,h2){font-weight:300;letter-spacing:-.025em}
/* bold: pill buttons, 12px cards, plain structural shadow, heavy tight type */
BOLD{--rc:12px;--rb:999px;
  --lift:0 4px 16px color-mix(in srgb,var(--ink) 14%,transparent)}
BOLD :is(h1,h2){font-weight:700;letter-spacing:-.03em}
BOLD .btn{font-weight:700}
.panel,.emblem,.claim-list,.map{border-radius:var(--rc)}
.btn{border-radius:var(--rb)}
.panel,.map{box-shadow:var(--lift,0 18px 40px -28px color-mix(in srgb,var(--ink) 40%,transparent))}
.callband .btn{box-shadow:0 4px 16px color-mix(in srgb,var(--ink) 22%,transparent)}
"""
POLISH_CSS += """
/* photos: hero image under a tint of the page's own hero colour, then a strip */
.hero-photo{position:absolute;inset:0;z-index:0}
.hero-photo img{width:100%;height:100%;object-fit:cover;display:block}
.hero-photo::after{content:"";position:absolute;inset:0;background:linear-gradient(90deg,
  color-mix(in srgb,var(--hero,var(--paper)) 96%,transparent) 25%,
  color-mix(in srgb,var(--hero,var(--paper)) 62%,transparent))}
.gallery{padding-block:0 clamp(2.5rem,6vw,5rem)}
.shots{display:grid;grid-template-columns:1.5fr 1fr 1fr;gap:clamp(8px,1.2vw,16px)}
.shots img{width:100%;height:clamp(170px,25vw,330px);object-fit:cover;display:block;border-radius:var(--rc,14px)}
.gallery-note{margin-top:.8rem;font-size:var(--step--1,.85rem);opacity:.7}
@media(max-width:720px){.shots{grid-template-columns:1fr 1fr}.shots img:first-child{grid-column:1/-1}
  .hero-photo::after{background:color-mix(in srgb,var(--hero,var(--paper)) 88%,transparent)}}
@media print{.hero-photo,.gallery{display:none}}
"""
POLISH_CSS += (_SYSTEMS_CSS.replace("WARM", _sel(_WARM)).replace("CRISP", _sel(_CRISP))
               .replace("BOLD", _sel(_BOLD)))

STYLE_TAG = f'<style id="polish">{POLISH_CSS}</style>'

_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment or "")).strip()


def restyle(page: str) -> str:
    """Apply the current finish to an already-saved demo page. Idempotent.

    Only the chrome changes: stylesheet layer, emblem, sample photos, call
    band, claim section, and placeholder wording. Menu items, hours, taglines and the
    business's own details are left exactly as stored.
    """
    if not page or 'id="claim"' not in page or "</head>" not in page:
        return page
    # A full-site preview (epic.py) carries its own photos and sections.
    if re.search(r"<body[^>]*\sdata-epic=", page):
        return page
    out = page

    # 1. stylesheet layer (replace our own block if a previous finish is there)
    out = re.sub(r'<style id="polish">.*?</style>', "", out, flags=re.S)
    out = out.replace("</head>", STYLE_TAG + "</head>", 1)

    m = re.search(r'<span class="brand">(.*?)</span>', out, flags=re.S)
    name_s = m.group(1).strip() if m else ""
    name = html.unescape(name_s)
    m = re.search(r'<body[^>]*\sdata-category="([a-z_]+)"', out)
    category = m.group(1) if m else "restaurant"
    m = re.search(r'<p class="eyebrow">(.*?)</p>', out, flags=re.S)
    label_s, _, city_s = (m.group(1) if m else "").partition(" · ")
    label_s, city_s = label_s.strip(), city_s.strip()

    # 2. emblem (either the old bare monogram or an earlier emblem)
    new_emblem = emblem_html(name, label_s, city_s, category)
    out, n = re.subn(r'<div class="emblem" aria-hidden="true">.*?</div>\s*(?=<dl class="facts">|</aside>)',
                     lambda _: new_emblem, out, count=1, flags=re.S)
    if not n:
        out = re.sub(r'<div class="mono" aria-hidden="true">.*?</div>',
                     lambda _: new_emblem, out, count=1, flags=re.S)

    # 3. a second line that only repeats the tagline
    lede = re.search(r'<p class="lede">(.*?)</p>', out, flags=re.S)
    atmo = re.search(r'\s*<p class="atmosphere">(.*?)</p>', out, flags=re.S)
    if lede and atmo and _text(lede.group(1)).strip(" .").lower() == _text(atmo.group(1)).strip(" .").lower():
        out = out.replace(atmo.group(0), "", 1)

    # 4. placeholder wording
    out = out.replace("<p>Your address here</p>",
                      f"<p>Serving {city_s} and nearby</p>" if city_s
                      else "<p>Address added when you claim</p>")
    out = re.sub(r"Sample prices — your real ([^<]*?) replaces these\.",
                 r"Sample prices — we swap in your real \1 when you claim it.", out)

    # 5. call band before Visit
    out = re.sub(r'<section class="callband">.*?</section>\s*', "", out, flags=re.S)
    m = re.search(r'<a class="callbar" href="tel:(\d+)">Call (.*?)</a>', out, flags=re.S)
    if m:
        band = callband_html(m.group(1), m.group(2).strip())
        out = out.replace('<section id="visit">', band + "\n\n" + '<section id="visit">', 1)

    # 6. sample photos: behind the hero, and a strip after the menu
    out = re.sub(r'<div class="hero-photo".*?</div>', "", out, count=1, flags=re.S)
    out = re.sub(r'<section class="gallery".*?</section>\s*', "", out, flags=re.S)
    out = out.replace('<header class="hero">', '<header class="hero">' + hero_photo_html(name, category), 1)
    gallery = gallery_html(name, category)
    if gallery:
        before = '<section class="callband">' if '<section class="callband">' in out else '<section id="visit">'
        out = out.replace(before, gallery + "\n\n" + before, 1)

    # 7. claim section: one price, the one Stripe bills
    out = re.sub(r'<section id="claim">.*?</section>', lambda _: claim_html(name_s),
                 out, count=1, flags=re.S)
    return out
