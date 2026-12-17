"""
The full-site preview: turns a finished demo into the whole website the owner
would get, for leads we have confirmed have no site of their own.

    epic(page) -> page

Like polish.restyle it edits a saved page in place and is idempotent. It reads
every fact (name, address, phone, rating) from the page itself, so nothing new
is claimed about the business:

  * photos match the cuisine, and stay labelled as sample
  * a labelled sample menu grows from five lines to a full grouped menu;
    a real menu (data-menu-source != "sample") is never touched
  * rating links out to Google; no review text is written for anyone
  * directions, a photo mosaic, a statement band, a footer

ponytail: grouped sample menus exist for the cuisines in MENUS only; any other
page keeps its five-line menu. Add a cuisine here when a lead needs it.
"""

import html
import re
import urllib.parse
import zlib

_PHOTO = "https://images.unsplash.com/photo-{}?w={}&q=70&auto=format&fit=crop"

# Unsplash free-licence photos, each one looked at before it was listed.
PHOTOS = {
    "bbq": ["1529193591184-b1d58069ecdd", "1592894869086-f828b161e90a", "1544025162-d76694265947",
            "1558030006-450675393462", "1504564321107-4aa3efddb5bd"],
    "pho": ["1582878826629-29b7ad1cdc43", "1576577445504-6af96477db52", "1503764654157-72d979d9af2f",
            "1555126634-323283e090fa", "1511910849309-0dffb8785146"],
    "taco": ["1599974579688-8dbdd335c77f", "1613514785940-daed07799d9b", "1565299585323-38d6b0865b47",
             "1552332386-f8dd00dc2f85", "1504544750208-dc0358e63f7f"],
    "thai": ["1559314809-0d155014e29e", "1562565652-a0d8f0c59eb4", "1548943487-a2e4e43b4853",
             "1455619452474-d2be8b1e70cd", "1569562211093-4ed0d0758f12"],
    "soul": ["1626645738196-c2a7c87a8f58", "1569058242253-92a9c755a0ec", "1606728035253-49e8a23146de",
             "1562967914-608f82629710", "1567620832903-9fc6debc209f"],
    "sandwich": ["1550507992-eb63ffee0847", "1539252554453-80ab65ce3586", "1481070414801-51fd732d7184",
                 "1509722747041-616f39b57569", "1528735602780-2552fd46c7af"],
    "breakfast": ["1533089860892-a7c6f0a88666", "1528207776546-365bb710ee93", "1484723091739-30a097e8f929",
                  "1525351484163-7529414344d8", "1567620905732-2d1ec7ab7445"],
    "bowl": ["1490474418585-ba9bad8fd0ea", "1505252585461-04db1eb84625", "1502741224143-90386d7f8c82",
             "1623065422902-30a2d299bbe4", "1511690743698-d9d85f2fbf38"],
    "latin": ["1512838243191-e81e8f66f1fd", "1615870216519-2f9fa575fa5c", "1464219222984-216ebffaaf85",
              "1551504734-5ee1c4a1479b", "1624300629298-e9de39c13be5"],
    "coffee": ["1495474472287-4d71bcdd2085", "1509042239860-f550ce710b93", "1555507036-ab1f4038808a",
               "1554118811-1e0d58224f24", "1501339847302-ac426a4a7cbb"],
}
_ROOMS = ["1517248135467-4c7edcad34c4", "1555396273-367ea4eb4db5"]   # two dining rooms
_PHOTO_FOR = {"honduran": "latin", "salvadoran": "latin"}

# Sample menus. Always shown under a "Sample menu" note.
MENUS = {
    "breakfast": [
        ("Breakfast, all day", [("Two-egg plate", "Eggs your way, toast, potatoes", 10),
                                ("Pancake stack", "Butter and warm syrup", 9),
                                ("French toast", "Thick-cut, powdered sugar", 10),
                                ("Breakfast tacos", "Two, on flour or corn", 7),
                                ("Three-egg omelet", "Pick your fillings", 12)]),
        ("Lunch", [("Cheeseburger", "Griddled, with fries", 12),
                   ("Club sandwich", "Turkey, bacon, toasted", 12),
                   ("Chicken-fried steak", "Cream gravy, two sides", 15),
                   ("Soup of the day", "Ask what's on", 6)]),
        ("Drinks & sweets", [("Coffee", "Bottomless", 3), ("Fresh orange juice", "By the glass", 4),
                             ("Milkshake", "Vanilla, chocolate, strawberry", 6),
                             ("Slice of pie", "Ask what's in the case", 5)]),
    ],
    "bbq": [
        ("From the pit", [("Brisket", "Sliced or chopped, by the half pound", 16),
                          ("Pork ribs", "By the half pound", 18),
                          ("Sausage", "By the link", 8),
                          ("Smoked chicken", "Half bird", 12)]),
        ("Plates & sandwiches", [("Two-meat plate", "Two sides, bread, pickles, onion", 19),
                                 ("Chopped beef sandwich", "On a soft bun", 10),
                                 ("Rib sandwich", "Bones in, sauce on the side", 12)]),
        ("Sides & sweets", [("Potato salad", "By the scoop", 4), ("Beans", "Slow-cooked", 4),
                            ("Coleslaw", "Cold and crisp", 4), ("Banana pudding", "While it lasts", 5)]),
    ],
    "pho": [
        ("Phở", [("Phở đặc biệt", "The house combination", 14), ("Phở tái", "Rare beef", 13),
                 ("Phở gà", "Chicken", 13), ("Phở chay", "Vegetables and tofu", 12)]),
        ("Bún & cơm", [("Bún thịt nướng", "Grilled pork over vermicelli", 13),
                       ("Bún chả giò", "Vermicelli with crispy rolls", 13),
                       ("Cơm tấm", "Broken rice, grilled pork", 14)]),
        ("Starters & drinks", [("Gỏi cuốn", "Fresh spring rolls, peanut sauce", 7),
                               ("Chả giò", "Crispy rolls", 7),
                               ("Cà phê sữa đá", "Iced coffee with condensed milk", 5),
                               ("Thai tea", "Iced", 4)]),
    ],
    "taco": [
        ("Tacos", [("Asada", "Grilled beef, onion, cilantro", 4), ("Pastor", "Marinated pork, pineapple", 4),
                   ("Pollo", "Grilled chicken", 4), ("Birria", "With consomé for dipping", 5),
                   ("Breakfast taco", "Egg and your pick", 4)]),
        ("Plates", [("Taco plate", "Three tacos, rice and beans", 13),
                    ("Quesadilla", "Cheese and your choice of meat", 10),
                    ("Torta", "On toasted telera", 11), ("Loaded fries", "Meat, cheese, crema", 11)]),
        ("Sides & drinks", [("Chips & salsa", "Made here", 4), ("Elote", "Street corn", 5),
                            ("Agua fresca", "Ask for today's flavors", 4), ("Mexican Coke", "Glass bottle", 3)]),
    ],
    "sandwich": [
        ("Hot", [("House hot sandwich", "Ask what's on the grill", 11), ("Grilled cheese", "Griddled golden", 8),
                 ("Patty melt", "Onions, rye", 11), ("Chopped beef", "On a soft bun", 10)]),
        ("Cold", [("Turkey", "Lettuce, tomato, mayo", 10), ("Ham & cheese", "On your choice of bread", 10),
                  ("Club", "Three layers, toasted", 12), ("Veggie", "Stacked high", 9)]),
        ("Sides & drinks", [("Soup", "The kitchen's call", 5), ("Chips", "By the bag", 2),
                            ("Potato salad", "By the scoop", 4), ("Sweet tea", "Or unsweet", 3)]),
    ],
    "coffee": [
        ("Espresso", [("Espresso", "Single or double", 4), ("Cortado", "Equal parts", 4),
                      ("Cappuccino", "Dry or wet", 5), ("Latte", "Hot or iced", 5), ("Mocha", "House chocolate", 6)]),
        ("Brewed & tea", [("House drip", "All day", 3), ("Pour over", "Rotating beans", 5),
                          ("Cold brew", "Steeped overnight", 5), ("Hot tea", "Ask for the list", 4),
                          ("Chai latte", "Hot or iced", 5)]),
        ("From the case", [("Croissant", "Baked each morning", 4), ("Muffin", "Ask what's today's", 4),
                           ("Breakfast taco", "While they last", 4), ("Cookie", "By the piece", 3)]),
    ],
    "soul": [
        ("Plates", [("Fried chicken", "Two sides and cornbread", 14),
                    ("Smothered pork chops", "Gravy, two sides", 15),
                    ("Fried catfish", "Cornmeal crust, two sides", 15),
                    ("Meatloaf", "Two sides and cornbread", 13)]),
        ("Sides", [("Mac & cheese", "Baked", 4), ("Collard greens", "Slow-cooked", 4),
                   ("Candied yams", "Sweet and soft", 4), ("Black-eyed peas", "By the bowl", 4),
                   ("Cornbread", "By the piece", 2)]),
        ("Sweets & drinks", [("Peach cobbler", "Warm", 5), ("Banana pudding", "While it lasts", 5),
                             ("Sweet tea", "Or unsweet", 3)]),
    ],
    "honduran": [
        ("Baleadas", [("Baleada sencilla", "Beans, cheese, crema", 4),
                      ("Baleada con huevo", "With scrambled egg", 5),
                      ("Baleada con todo", "Egg, avocado, and meat", 7)]),
        ("Platos", [("Pollo chuco", "Fried chicken over tajadas", 13),
                    ("Carne asada", "Rice, beans, tortillas", 16),
                    ("Plato típico", "A little of everything", 15),
                    ("Pescado frito", "Whole fried fish", 17)]),
        ("Para acompañar", [("Tajadas", "Fried green plantain", 5), ("Plátano maduro", "With crema", 5),
                            ("Horchata", "House-made", 4), ("Café", "Hot", 3)]),
    ],
}

# Label, tagline, second line for cuisines the generator has no profile for.
COPY = {
    "soul": ("soul food", "Plates that taste like Sunday.", "Fried, smothered, and slow-cooked."),
    "honduran": ("Honduran kitchen", "Baleadas and plates like home.", "Hot off the comal, all day."),
    "salvadoran": ("Salvadoran kitchen", "Pupusas off the griddle.", "Curtido, salsa roja, and a full plate."),
    "thai": ("Thai kitchen", "Noodles, curry, and heat.", "Made to order, as spicy as you like."),
}

_NAME_RULES = (
    (re.compile(r"soul\s*food", re.I), "soul"),
    (re.compile(r"hondure", re.I), "honduran"),
    (re.compile(r"salvador|pupus", re.I), "salvadoran"),
    (re.compile(r"\bthai\b", re.I), "thai"),
    (re.compile(r"bbq|barbe?[cq]ue", re.I), "bbq"),
    (re.compile(r"taco|taqueria", re.I), "taco"),
)

EPIC_CSS = """
body[data-epic] .hero{--hero:var(--ink);--on-hero:var(--paper);background:var(--ink);color:var(--paper);
  min-height:min(92svh,880px);display:grid;align-items:end}
body[data-epic] .hero-photo::after{content:"";position:absolute;inset:0;background:
  linear-gradient(180deg,color-mix(in srgb,var(--ink) 34%,transparent) 0%,color-mix(in srgb,var(--ink) 30%,transparent) 35%,
  color-mix(in srgb,var(--ink) 88%,transparent) 100%),
  linear-gradient(90deg,color-mix(in srgb,var(--ink) 55%,transparent),transparent 70%)}
body[data-epic] .hero .atmosphere{color:color-mix(in srgb,var(--paper) 72%,transparent)}
body[data-epic] .hero .btn.ghost{color:var(--paper);border-color:color-mix(in srgb,var(--paper) 45%,transparent);background:color-mix(in srgb,var(--ink) 35%,transparent)}
body[data-epic] .hero::after{display:none}
body[data-epic] .hero .ticket{--on-hero:var(--ink);color:var(--ink)}
body[data-epic] .hero h1{font-size:clamp(2.9rem,1.6rem + 6vw,6.6rem);line-height:.98;text-wrap:balance}
body[data-epic] .hero .lede{font-size:var(--step-1)}
.eticker{overflow:hidden;background:var(--accent);color:var(--ink);padding-block:.85rem;white-space:nowrap}
.eticker div{display:inline-flex;gap:2.2rem;padding-left:2.2rem;font-family:var(--display);font-size:var(--step-1)}
.eticker span::after{content:"✦";margin-left:2.2rem;opacity:.55;font-size:.7em;vertical-align:middle}
.emenu-t{font-family:var(--display);font-size:var(--step-1);margin:2.6rem 0 1.4rem;display:flex;align-items:center;gap:1rem}
.emenu-g:first-child .emenu-t{margin-top:0}
.emenu-t::after{content:"";flex:1;height:1px;background:var(--line-strong)}
.eband{position:relative;padding-block:clamp(5rem,14vw,10rem);color:var(--paper);background:var(--ink) center/cover no-repeat;
  text-align:center;isolation:isolate}
.eband::before{content:"";position:absolute;inset:0;z-index:-1;background:color-mix(in srgb,var(--ink) 72%,transparent)}
.eband .kicker{color:var(--accent);display:flex;justify-content:center}
.eband blockquote{font-family:var(--display);font-size:clamp(1.9rem,1.2rem + 3.4vw,4rem);line-height:1.08;
  max-width:18ch;margin-inline:auto;text-wrap:balance}
@media(min-width:900px) and (hover:hover){.eband{background-attachment:fixed}}
body[data-epic] .egal{padding-block:clamp(3.2rem,7.5vw,6rem)}
.egal .shots{display:grid;gap:clamp(8px,1.2vw,14px);grid-template-columns:repeat(2,1fr)}
.egal .shots img{width:100%;height:100%;aspect-ratio:4/3;object-fit:cover;border-radius:var(--rc);display:block}
.egal .shots img:first-child{grid-column:span 2}
@media(min-width:800px){.egal .shots{grid-template-columns:repeat(4,1fr);grid-auto-rows:clamp(150px,17vw,230px)}
  .egal .shots img{aspect-ratio:auto}
  .egal .shots img:first-child{grid-column:span 2;grid-row:span 2}}
.erev-grid{display:grid;gap:var(--gap);align-items:center}
@media(min-width:900px){.erev-grid{grid-template-columns:1fr 1fr}}
.erev-n{font-family:var(--display);font-size:clamp(4.5rem,3rem + 8vw,9rem);line-height:.9;letter-spacing:-.04em}
.erev-s{color:var(--accent);font-size:var(--step-2);letter-spacing:.12em}
.erev-card{background:var(--paper);border:1px solid var(--line);border-radius:var(--rc);padding:clamp(1.4rem,3vw,2.4rem);
  display:grid;gap:1.2rem;justify-items:start}
.erev-card p{color:var(--muted)}
body[data-epic] .map{height:clamp(320px,42vw,460px)}
.edir{margin-top:.8rem}
.efoot{background:var(--ink);color:var(--paper);padding-block:clamp(2.6rem,6vw,4.5rem);
  border-top:1px solid color-mix(in srgb,var(--paper) 14%,transparent)}
.efoot-grid{display:grid;gap:2rem}
@media(min-width:800px){.efoot-grid{grid-template-columns:1.4fr 1fr 1fr;align-items:start}}
.efoot b{font-family:var(--display);font-size:var(--step-2);font-weight:400;display:block;margin-bottom:.6rem}
.efoot h3{font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--accent);margin-bottom:.8rem;font-family:var(--body)}
.efoot a{color:inherit;display:inline-block;min-height:44px;line-height:44px;margin-right:1.2rem}
.efoot p{opacity:.8}
@media (prefers-reduced-motion:no-preference){
  body[data-epic] .hero-photo img{animation:ezoom 22s ease-out both}
  @keyframes ezoom{from{scale:1.14}to{scale:1}}
  .eticker div{animation:eslide 38s linear infinite}
  @keyframes eslide{to{translate:-50% 0}}
  @supports ((animation-timeline:view()) and (animation-range:entry)){
    body[data-epic] :is(.sec-h,.emenu-g,.egal .shots img,.erev-grid>*,.panel,.eband blockquote){
      animation:erise linear both;animation-timeline:view();animation-range:entry 0% entry 70%}
    @keyframes erise{from{opacity:0;translate:0 32px}to{opacity:1;translate:0 0}}
  }
}
@media print{.eticker,.eband,.efoot{display:none!important}}
"""
STYLE_TAG = f'<style id="epic">{EPIC_CSS}</style>'


def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment or "")).strip()


def cuisine_of(page: str, name: str) -> str:
    """The cuisine this page should be dressed as."""
    for rx, key in _NAME_RULES:
        if rx.search(name):
            return key
    m = re.search(r'<body[^>]*\sdata-cuisine="([a-z_]+)"', page)
    c = m.group(1) if m else ""
    menu = re.search(r'<section id="menu".*?</section>', page, flags=re.S)
    if re.search(r"a[cç]a[ií]|smoothie", menu.group(0) if menu else "", re.I):
        return "bowl"
    if c in PHOTOS or c in MENUS:
        return c
    m = re.search(r'<body[^>]*\sdata-category="([a-z_]+)"', page)
    return "coffee" if (m and m.group(1) == "cafe") else ""


def _pics(name: str, cuisine: str):
    """(hero, band, gallery[5]) photo ids, rotated per business so neighbours differ."""
    ids = PHOTOS.get(_PHOTO_FOR.get(cuisine, cuisine))
    if not ids:
        return None
    k = zlib.crc32(name.lower().encode())
    ids = ids[k % len(ids):] + ids[:k % len(ids)]
    return ids[0], _ROOMS[k % 2], ids[1:5] + [_ROOMS[1 - k % 2]]


def _menu_html(groups, board: bool) -> str:
    out = []
    for title, items in groups:
        if board:
            rows = "".join(
                f'<li class="board-row"><h3>{_e(t)}</h3><span class="rule" aria-hidden="true"></span>'
                f'<span class="price-n">${p}</span><p>{_e(d)}</p></li>' for t, d, p in items)
            body = f'<ul class="board">{rows}</ul>'
        else:
            rows = "".join(
                f'<li class="item"><div class="item-h"><h3>{_e(t)}</h3><span class="dots" aria-hidden="true"></span>'
                f'<span class="price-n">${p}</span></div><p>{_e(d)}</p></li>' for t, d, p in items)
            body = f'<ul class="menu">{rows}</ul>'
        out.append(f'<div class="emenu-g"><h3 class="emenu-t">{_e(title)}</h3>{body}</div>')
    return '<div class="emenu">' + "".join(out) + "</div>"


def epic(page: str) -> str:
    if not page or '<header class="hero">' not in page or "<body" not in page:
        return page
    out = page

    # 0. take our own earlier work back out, so a second run lands in the same place
    out = re.sub(r'<style id="epic">.*?</style>', "", out, flags=re.S)
    out = re.sub(r"<!--e:(\w+)-->.*?<!--/e:\1-->", "", out, flags=re.S)
    out = re.sub(r'<li class="desk" data-e>.*?</li>', "", out, flags=re.S)

    m = re.search(r'<span class="brand">(.*?)</span>', out, flags=re.S)
    name = _text(m.group(1)) if m else ""
    cuisine = cuisine_of(out, name)
    pics = _pics(name, cuisine)
    if not name or not pics:
        return page
    hero_id, band_id, shots = pics

    if cuisine in COPY:
        label, tagline, second = COPY[cuisine]
        old = re.search(r'<p class="eyebrow">(.*?)</p>', out, flags=re.S)
        old_label = old.group(1).partition(" · ")[0].strip() if old else ""
        if old_label:
            out = out.replace(f'<p class="eyebrow">{old_label}', f'<p class="eyebrow">{_e(label)}', 1)
            out = out.replace(f"</svg>{old_label}</span>", f"</svg>{_e(label)}</span>", 1)
        out = re.sub(r'<p class="lede">.*?</p>', lambda _: f'<p class="lede">{_e(tagline)}</p>', out, count=1, flags=re.S)
        out = re.sub(r'<p class="atmosphere">.*?</p>', lambda _: f'<p class="atmosphere">{_e(second)}</p>',
                     out, count=1, flags=re.S)

    m = re.search(r'<a class="callbar" href="tel:(\d+)">Call (.*?)</a>', out, flags=re.S)
    tel, phone = (m.group(1), _text(m.group(2))) if m else ("", "")
    m = re.search(r"<h3[^>]*>Where</h3>\s*<p>(.*?)</p>", out, flags=re.S)
    address = _text(m.group(1)) if m else ""
    if address.startswith(("Serving ", "Address added")):
        address = ""
    m = re.search(r"([0-5]\.\d) on Google", out)
    rating = float(m.group(1)) if m else None
    m = re.search(r'<p class="lede">(.*?)</p>', out, flags=re.S)
    lede = _text(m.group(1)) if m else ""
    m = re.search(r'<p class="eyebrow">(.*?)</p>', out, flags=re.S)
    city = _text(m.group(1)).partition(" · ")[2] if m else ""
    place_q = urllib.parse.quote_plus(", ".join(x for x in (name, address or city) if x))

    out = out.replace("</head>", STYLE_TAG + "</head>", 1)
    if not re.search(r"<body[^>]*\sdata-epic=", out):
        out = out.replace("<body ", '<body data-epic="1" ', 1)

    # 1. hero photo for this cuisine (the LCP image: high priority, never lazy)
    out = re.sub(
        r'<div class="hero-photo".*?</div>',
        lambda _: (f'<div class="hero-photo" aria-hidden="true"><img src="{_PHOTO.format(hero_id, 1800)}" alt="" '
                   f'fetchpriority="high" width="1800" height="1200"></div>'),
        out, count=1, flags=re.S)

    # 2. a fuller menu, only where the page already shows a labelled sample
    sec = re.search(r'(<section id="menu" data-menu-source="sample"><div class="wrap">\s*'
                    r'<div class="sec-h">.*?</h2></div>\s*</div>)(.*?)(</div></section>)', out, flags=re.S)
    if sec and cuisine in MENUS:
        board = 'class="board' in sec.group(2)
        what = _text(re.search(r"<h2>(.*?)</h2>", sec.group(1), flags=re.S).group(1)).lower()
        body = (f'\n  {_menu_html(MENUS[cuisine], board)}\n'
                f'  <p class="sub" style="margin-top:1.6rem">Sample {_e(what)} and prices — '
                f'we swap in your real {_e(what)} when you claim it.</p>\n')
        out = out[:sec.start(2)] + body + out[sec.end(2):]

    # 3. ticker of what's on the menu, under the hero
    menu = re.search(r'<section id="menu".*?</section>', out, flags=re.S)
    titles = [_text(t) for t in re.findall(r"<h3>(.*?)</h3>", menu.group(0) if menu else "", flags=re.S)]
    titles = [t for t in titles if len(t) <= 28][:10]
    if len(titles) >= 4:
        run = "".join(f"<span>{_e(t)}</span>" for t in titles)
        out = out.replace(
            "</header>", f'</header><!--e:ticker-->\n<div class="eticker" aria-hidden="true">'
            f"<div>{run}{run}</div></div><!--/e:ticker-->", 1)

    # 4. photo mosaic in place of the three-photo strip, with a statement band above it
    gal = (f'<section class="gallery egal" id="photos" aria-label="Photos"><div class="wrap">'
           f'<div class="sec-h"><div><p class="kicker">A look inside</p><h2>Photos</h2></div></div>'
           f'<div class="shots">'
           + "".join(f'<img src="{_PHOTO.format(i, 1100 if n == 0 else 700)}" alt="Sample photo" '
                     f'loading="lazy" width="900" height="600">' for n, i in enumerate(shots))
           + '</div><p class="gallery-note">Sample photos — we swap in your own when you claim it.</p></div></section>')
    band = (f'<!--e:band--><section class="eband" style="background-image:url({_PHOTO.format(band_id, 1800)})">'
            f'<div class="wrap">{f"<p class=kicker>{_e(city)}</p>" if city else ""}'
            f'<blockquote>{_e(lede)}</blockquote></div></section>\n\n<!--/e:band-->') if lede else ""
    out, n = re.subn(r'<section class="gallery[^"]*".*?</section>', lambda _: band + gal, out, count=1, flags=re.S)
    if not n:
        before = '<section class="callband">' if '<section class="callband">' in out else '<section id="visit">'
        out = out.replace(before, band + gal + before, 1)

    # 5. rating, with the reviews left on Google where they are real
    if rating:
        full = int(round(rating))
        rev = (f'<!--e:rev--><section id="reviews"><div class="wrap erev-grid">'
               f'<div><p class="kicker">What people say</p><p class="erev-n">{rating:.1f}</p>'
               f'<p class="erev-s" aria-label="{rating:.1f} out of 5 on Google">{"★" * full}{"☆" * (5 - full)}</p></div>'
               f'<div class="erev-card"><h2>Rated {rating:.1f} on Google</h2>'
               f'<p>Your favorite reviews go here. We pull them in from Google when you claim the site.</p>'
               f'<a class="btn" href="https://www.google.com/maps/search/?api=1&amp;query={place_q}" '
               f'target="_blank" rel="noopener">Read the reviews on Google</a></div>'
               f'</div></section>\n\n<!--/e:rev-->')
        before = '<section class="callband">' if '<section class="callband">' in out else '<section id="visit">'
        out = out.replace(before, rev + before, 1)

    # 6. directions
    if address:
        out = re.sub(
            r"(<h3[^>]*>Where</h3>\s*<p>.*?</p>)",
            lambda mm: (mm.group(1) + f'<!--e:dir--><p class="edir"><a class="btn" '
                        f'href="https://www.google.com/maps/dir/?api=1&amp;destination={place_q}" '
                        f'target="_blank" rel="noopener">Get directions</a></p><!--/e:dir-->'),
            out, count=1, flags=re.S)

    # 7. nav + footer
    links = '<li class="desk" data-e><a href="#photos">Photos</a></li>'
    if rating:
        links += '<li class="desk" data-e><a href="#reviews">Reviews</a></li>'
    out = out.replace('<li class="desk"><a href="#visit">', links + '<li class="desk"><a href="#visit">', 1)
    foot = (f'<!--e:foot-->\n<div class="efoot"><div class="wrap efoot-grid">'
            f'<div><b>{_e(name)}</b><p>{_e(lede)}</p></div>'
            f'<div><h3>Find us</h3><p>{_e(address or city)}</p>'
            + (f'<p><a href="tel:{tel}">{_e(phone)}</a></p>' if tel else "")
            + '</div><div><h3>Explore</h3><p><a href="#menu">Menu</a><a href="#photos">Photos</a>'
            + ('<a href="#reviews">Reviews</a>' if rating else "")
            + '<a href="#visit">Visit</a></p></div></div></div><!--/e:foot-->')
    out = out.replace("</main>", "</main>" + foot, 1)
    return out


def demo() -> None:
    """Smallest check: runs twice to the same page, and leaves a real menu alone."""
    def page(source, items):
        return (f'<html><head></head><body class="x" data-category="restaurant" data-cuisine="bbq"><nav><span class="brand">'
                f"Sam&#x27;s BBQ</span><ul><li class=\"desk\"><a href=\"#visit\">Visit</a></li></ul></nav>"
                f'<header class="hero"><div class="hero-photo" aria-hidden="true"><img src="x"></div>'
                f'<p class="eyebrow">bbq joint · Austin</p><p class="lede">Smoke and time.</p>'
                f"<dd>4.4 on Google</dd></header><main>"
                f'<section id="menu" data-menu-source="{source}"><div class="wrap">\n<div class="sec-h">\n'
                f"<div><p class=\"kicker\">k</p><h2>Menu</h2></div>\n</div>\n<ul class=\"menu\">{items}</ul>\n</div></section>"
                f'<section class="gallery"><img src="g"></section><section id="visit"><h3>Where</h3>\n<p>2000 E 12th St</p>'
                f"</section></main><a class=\"callbar\" href=\"tel:5125550100\">Call (512) 555-0100</a></body></html>")
    items = "<li class=\"item\"><h3>Brisket</h3></li>" * 5
    once = epic(page("sample", items))
    assert epic(once) == once, "not idempotent"
    assert "From the pit" in once and "Sample menu and prices" in once
    assert 'fetchpriority="high"' in once and once.count('loading="lazy"') == 5
    real = epic(page("menu_page", "<li class=\"item\"><h3>Their Real Dish</h3></li>" * 5))
    assert "Their Real Dish" in real and "From the pit" not in real
    print("epic ok")


if __name__ == "__main__":
    demo()
