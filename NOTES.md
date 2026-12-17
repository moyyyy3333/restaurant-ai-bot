# Shared findings log

Append with a date and your name. Dead ends are as valuable as wins — the
other agent can't see your session.

## 2026-09-07 — grok (ops Prospect Board CM fold-in)

- PR #11 `/ops` already had the cream/orange shell, Focus, Rhythm, Waves,
  Claim column, and Turso refresh. The live gaps vs the CM screenshot were
  header Reload/Pop out, the orange Quick Note box (Copy for Claude/CoS +
  PIPELINE/RESEARCH/IDEA chips), Auto-prep ON · 9 AM CT, and Focus title
  using a middle dot (`Vertical • Territory`).
- Quick Note is an operator scratch pad persisted in `ops_meta.quick_note`.
  Tag chips prepend into the textarea; they do not write fake business facts.
- "Re-run today's prep" stamps `last_prep_at` and reloads Turso counts. It
  does **not** call `/pipeline/run` — that would spend shared LocationIQ /
  Google Places budget and can send. Keep pipeline runs on `/board` or the
  GH Action (cron `17 14 * * *` ≈ 9:17 AM CT).
- Weekly rotation labels are now Restaurant · Cafe · Trades · Salon · Auto ·
  Other (Foundry Growth buckets). Other is a catch-all card, not a weekday.
  HVAC/Pool are still not live categories — don't invent scanner types.
- Demo CTA chip on each row: Order (food) · Book (salon/appointments) ·
  Quote (trades/auto) · Call (else). Focus one-liner:
  `{city} none-site locals — Order for food, Book/Quote/Call for trades.`
- Claim strip copy: `$99 builds it. Care keeps it live.` Stripe checkout
  path and the Claim column stay.

## 2026-09-07 — claude

- **All 402 leads have a demo site; none have an email.** The outreach funnel
  has never sent a message. `pipeline.run_daily` reports `emails_found: 0`.
- **Hunter/Apollo can't fix that.** `scanner/email_finder.py:81` needs a domain
  from the business website. Miami `website_status`: none 138, unknown 9,
  has_site 1. So domain-based lookup applies to ~3% of leads. Hunter key is
  wired anyway (budget 8/day) but don't build around it.
- **Overpass API (OpenStreetMap) is free** — no key, no account, no quota.
  One Miami query returned 2,143 POIs, of which 135 had a phone and no
  website, 121 not already in our DB. This is the same underlying data
  LocationIQ resells. Endpoint: `https://overpass-api.de/api/interpreter`,
  POST `data=<QL>`. Coverage is volunteer-driven, so Brickell/South Beach are
  well mapped and Hialeah/Kendall are thin — don't read counts as truth.
- Backfilled 11 Miami lead phones from OSM at zero API cost (11 → 22 with
  phone). Matched on normalized name; crude, fine at this size, will produce
  false positives at scale.
- **Google Places already returned no phone for most leads** — 137/148 Miami
  businesses genuinely have none stored, and the data isn't hiding in the
  `businesses` table either. Re-enriching costs ~$0.032/call and won't
  necessarily find one.
- Budgets are shared single rows and were both exhausted by ~17:00 UTC.
  Use `scripts/coord.py budget` to reserve a slice first.

## 2026-09-07 (later) — claude

- **Scope correction from Matt: this is for ANY local business without a
  website, not just restaurants.** Acted on it:
  - `config.BUSINESS_CATEGORIES` 26 → 29 (added `pool`, `hvac`, `lawn` — the
    trades on the Treasure Coast board that the backend couldn't generate for).
  - Added `treasure-coast` to `config.CITIES` (Port St. Lucie, Fort Pierce,
    Stuart, Vero Beach, Jensen Beach, Palm City, Sebastian).
  - `scripts/free_leads.py` queries ~60 OSM categories: trades, salons, auto,
    clinics, retail, offices — not just food.
- **Chain filtering was broken and let franchises into the lead list.**
  `scanner.py:389` did `name.lower() in CHAIN_NAMES` (exact match), so
  "Subway #4471", "CVS Pharmacy" and "Cracker Barrel" all passed as leads.
  Fixed at the root: `config.is_chain()` does substring matching, list grown
  22 → ~120, and both scanner.py and free_leads.py call it. Anyone adding a
  new lead source should call `config.is_chain()` too.
- **Free lead yield, no API spend** (`scripts/free_leads.py <city>`):
  - miami: 234 businesses with phone + no website, 222 new. Broad mix —
    restaurant 58, clothes 22, convenience 13, furniture 13, pharmacy 8,
    hairdresser 8, gym 8, jewelry 6.
  - treasure-coast: only 11. **OSM coverage there is thin** — it's a lower
    density area with fewer mappers. Treasure Coast will need paid Google /
    LocationIQ calls to build a real list; Miami does not.
- Nothing inserted into the DB yet. `--insert` dedupes on normalized name AND
  last-10-digits of phone (OSM rows have no google_place_id).
- **Resend is now Pro**, and a new full-access API key is on Render.
  `FROM_EMAIL` moved to `hello@outreach.foundrydesk.vip`.
  `onboarding@resend.dev` only ever delivers to your own address, so outreach
  from it would have silently failed even on a paid plan.
- Added `outreach.foundrydesk.vip` to *our* Resend team rather than fighting
  over `mail.foundrydesk.vip` (which lives in the builder's team). Its 3 DNS
  records are NOT in cPanel yet — `scripts/dns_add.py` writes them via cPanel
  UAPI once a cPanel API token exists. Until then the domain is unverified
  and sending will fail.

## 2026-09-07 — grok (demo index)

- Public demo URL pattern is `/demo/{token}` on
  `https://restaurant-ai-bot-two.vercel.app` (`server.py`, `pipeline.py`,
  `bot.py`, `ops.py`). Confirmed live: Thien An Sandwiches
  `/demo/EBMKiuowROVS` returns 200.
- Production `/stats` at that host: **420** `demo_sites` rows, **401** leads
  with a `demo_token`. No Turso credentials in the cloud-agent env.
  `demos/*.html` is gitignored, so there is no committed HTML filename list.
- Recovered **86** real tokens only: 85 from public Daily lead pipeline
  `/pipeline/run` JSON `sites[]` logs, plus Cream Parlor `QDfZzeoBRE9n`
  from the Growth pitch-pool / PR 18 live fetch. Do not treat 86 as the
  full production set.
- `GET /demo/{token}` rebuilds the page with `fetch_place=True` and can
  spend Google Places budget. Do not scrape all 401 to discover tokens.
- Re-run the full index when Turso is available:
  `TURSO_DATABASE_URL=… TURSO_AUTH_TOKEN=… python3 scripts/export_demos_index.py`
## 2026-09-07 (evening) — claude

- `outreach.foundrydesk.vip` DNS is **done** in cPanel (3 records, no dupes,
  builder's `mail.foundrydesk.vip` untouched). Published DKIM matches Resend's
  expected value byte-for-byte (218 chars). Domain still shows `pending` —
  that is Resend/SES resolver lag, not a records problem. Re-trigger with:
  `curl -X POST https://api.resend.com/domains/<id>/verify -H "Authorization: Bearer $RESEND_API_KEY"`
  Domain id: 7388a870-1a34-408b-bcba-ce84d7133a52
- **cPanel API tokens are NOT available on this Namecheap plan.** "Manage API
  Tokens" appears in the sidebar but `security/api_tokens/index.html` 404s and
  the link does not navigate. So `scripts/dns_add.py` cannot be used against
  server229 — DNS still needs an SSO'd browser session via
  ap.www.namecheap.com > Hosting List > GO TO CPANEL. This is the strongest
  argument for moving DNS to Cloudflare, whose API tokens do work.
- **Sending chain is proven**: live email sent via Resend from the verified
  `fitnessprotocol.store` (id 9247330d). Pro plan, key, and delivery all work.
  `onboarding@resend.dev` only delivers to your own address — never use it for
  outreach, it fails silently.
- Free lead insert done: **596 leads total, 267 with phone** (was 402 / 22).
  194 new Miami businesses from OSM at zero API cost, cross-industry.
  195 leads still need demo sites generated.

## 2026-09-13 — claude  (THE bug: bot had never sent an email)

**Root cause of zero sends since launch:** `emailer.py` called the Resend API
without a `User-Agent` header. Resend sits behind Cloudflare, which rejects
urllib's default agent with **403 error 1010**. `send_proposal()` returned
`None` on that path *without appending to `errors[]`*, so every pipeline run
reported `"ok": true, "errors": [], "proposals_sent": 0` — a green check on a
send that never happened. Fixed; first two emails delivered 16:17 UTC.
If you add any new Resend call, set a User-Agent (same trap hit `dns_add.py`).

Other fixes today, all pushed, 42 tests green:
- `db.leads_needing_email` had no ORDER BY, so 267 phone-only leads filled the
  daily LIMIT and email-bearing leads were never reached. Now email-first.
- `pipeline.py` passed a bare name to `check_website` when a lead had no
  street address; Google can't match that. Now qualifies with city (~75%).
- Verification is cached 30 days (`leads.website_verified_at`). The send gate
  used to re-call Google per candidate and ignore stored status — which both
  wasted the bulk-verify spend and skipped everything once the budget ran out.
  "unknown" is never cached.
- `pipeline.yml` used `curl -f -s`, hiding the response body; a 500 gave no
  reason at all. Now prints the JSON.

**Mistake to not repeat:** `verify_leads.py` stored Google's phone only when
the lead had no address, discarding ~541 numbers from responses already paid
for (~$18 run). Condition fixed, but those numbers are gone unless re-fetched.

**Free phone backfill** (`scripts/backfill_phones.py`, OSM/Overpass, no cost):
austin 72/150 matched, houston 19/61. **Miami failed with Overpass HTTP 504 —
not yet run; retry it.** Overpass 504s on large bboxes; retry or shrink `pad`.

**Standing constraint:** only 25 of 617 leads have an email. The 21 imported
contractors have no street address, so Google returns a *different* business
and they stay `unknown`. Leads with addresses (576) almost never have emails.
Phone is the reachable channel: 300+ leads now have numbers.

## 2026-09-24 — grok (Claim for $99 on the landing)

- Buyer-facing production is `https://restaurant-ai-bot-two.vercel.app/` (Vercel
  Flask project `restaurant-ai-bot`, same Turso as Render). Render
  `https://restaurant-ai-bot-n844.onrender.com/` is the long-running twin.
  Both served the landing with only **Get free preview** — no Claim, no
  Checkout. `/claim/start` 404'd without a demo token, so a landing visitor
  could not pay.
- Stripe is already in `claim.py` ($99 + Care $29/mo / $249/yr, inline
  `price_data` when Price IDs are empty). Vercel already has
  `STRIPE_SECRET_KEY` / `STRIPE_PUBLISHABLE_KEY`. No `STRIPE_PRICE_*` on
  Vercel — Checkout will name the $99 line **Local Web Studio — site claim**.
  `STRIPE_WEBHOOK_SECRET` is not on Vercel; keep the webhook on Render
  (`/webhook/stripe`) and add the Vercel host if success URLs stay there.
- Extending, not rewriting: public `POST /api/claim/checkout` (no ops lock),
  guest `/claim/start`, landing primary CTA **Claim for $99**, Care buttons
  visible, cancel URL is `/`, success page tells the buyer to reply to
  dealermatt72@me.com. Demo category CTAs (Order / Book / Quote / Call) were
  not changed.
- Do not add `vercel.json` — `tests/test_deployment_config.py` still requires
  Render as the only committed runtime. Vercel deploys from dashboard/Git.

## 2026-12-16 — claude (Vercel twin down; Render is the public host)

- `restaurant-ai-bot-two.vercel.app` returns **402 DEPLOYMENT_DISABLED**: the whole
  Vercel account (letsgomo52-2665, 15 projects) is paused on a Hobby usage limit.
- Render serves everything: landing, `/demo/<token>`, `/claim/start` → live Stripe
  Checkout, `/claim/success`. `vars.PUBLIC_BASE_URL` is already Render, so new demo
  links and Stripe success/cancel URLs never pointed at Vercel. No `vercel.app`
  string is stored in `demo_sites`, `leads`, `claims` or `ops_meta`.
- Swapped every committed buyer-facing URL (README, demos-index, seed, menu-source
  report) to Render. Export script still parses old Vercel rows.
- Pipeline is idle, not broken: every daily run is `scanned_new 0, sites 0,
  emails_found 0, proposals 0` while spending ~12 LocationIQ calls. Newest lead
  2026-09-13, last email 2026-10-26, 25/617 leads have an email. Needs Matthew's call.

## 2026-12-16 — claude (demo site design pass)

- Live demos showed **$299** in the "Make it real" section while the claim bar and
  Stripe charged **$99**: Render has `PRICE_USD=299`, and `generator.py` printed
  `PRICE_USD`. It now prints `BUILD_PRICE_USD`, the amount `claim.py` bills.
- Hero: the 88px monogram circle became an emblem card (initials, trade, city);
  soft accent glow on every hero; blueprint grid on trade heroes.
- Initials skip apostrophes ("Tommy's Kitchen" was TS, now TK). The line under
  the tagline is dropped when it repeats the tagline (plumbers showed it twice).
- "Your address here" is gone: no address → "Serving <City> and nearby".
- Fixed px font sizes → rem; sections fade up on scroll (CSS only, feature-gated,
  off for reduced motion).
- Existing demos are cached HTML in `demo_sites.html`, so they keep the old look
  (and the $299 line) until rebuilt. Not rebuilt — shared DB, needs Matthew's OK.

## 2026-12-17 — claude (design v2 + restyle of saved demos)

- New `polish.py`: one theme-independent CSS layer plus emblem (with a trade
  icon), a "Questions? Call us." band, and a two-column claim section with a
  what-you-get list. `generator.py` uses it for new sites.
- **Do not regenerate saved demos to change the look** — `rebuild_demo` runs with
  `use_ai=False, fetch_place=False` and would drop the 133 real menus and 74
  hour tables. Use `scripts/restyle_demos.py --write`: it changes chrome only,
  is idempotent, and compare-and-swaps each row.
- Backup of all 636 `demo_sites` rows before the restyle is on Matthew's Mac
  (`~/Projects/restaurant-ai-bot-demo-backup-2026-12-17/demo_sites.json`).

## 2026-12-17 — claude (design v3: per-trade systems + motion spec)

- `polish.py` now sets shape/depth/weight per kind of business by
  `body[data-category]`: warm (food, cafe, beauty: 20px cards, three-layer
  shadow), crisp (care, office: tight radii, tinted under-shadow, light
  headings), bold (trades: pill buttons, heavy tight headings). Colours and
  fonts stay each business's own.
- Motion: 600ms ease-out hero entrance with 60ms stagger, scroll reveal, 1.02
  hover scale, all inside `prefers-reduced-motion: no-preference`.
- Fixed: `restyle()` read the category from the CSS it had just injected
  (first `data-category=` match), so every emblem got the food icon. It now
  reads the `<body>` tag. Re-run `restyle_demos.py --write` after any change.

## 2026-12-17 — claude (why nothing sells: reach, not software)

- **Lead finder is dead:** LocationIQ answers `401 Key not active`, so the
  daily scan has added 0 leads since 2026-09-13. Not fixed on purpose: more
  leads do not help while the 548 we have cannot be reached.
- **Only 15 businesses have ever been pitched.** 563 demos are built and
  uncontacted; 329 of those have a phone, 0 have an email.
- **Email cannot be the channel.** Checked OpenStreetMap for Miami: 1,730
  named businesses with no website, 6 list an email, 226 list a phone.
- **SMS is not configured** (no Twilio secrets), and cold marketing texts need
  opt-in under carrier rules and Texas/Florida law. Not turned on.
- **Send queue bug fixed:** `leads_needing_email` kept returning dead leads,
  which filled the daily limit forever. They are excluded now.
- **Board has a call list** (`/board`): uncontacted phone leads, most-viewed
  demos first, with Text (opens the operator's own Messages app with the pitch
  and demo link filled in), Call, Demo, Done. Text/Done set status `proposed`
  and `emailed=1` so the daily job never pitches the same lead again.

## 2026-12-17 — claude (demos look finished: sample photos)

- Founder: "they should get a preview of finished site so they know what
  theirs will look like." This reverses the earlier "no sample image" choice.
- `polish.py` adds a hero photo and a three-photo strip, free-licence stock
  matched to the kind of business, labelled on the page as sample photos.
  Kinds with no fitting set (clinics, offices, shops, tattoo) get none.
- Real photos are not available: Places returned no `photos` and no `reviews`
  for this API key, even for a business with 4,034 reviews.
- Saved pages get it through `scripts/restyle_demos.py --write`.

## 2026-12-17 — claude (lead list was wrong: deep website check)

- Founder asked to double-check that leads really have no website. They did
  not: of the first 99 leads Google answered for, 33 have a live site
  (Torchy's Tacos, Hopdoddy, Salata...) and 24 are permanently closed. A free
  check of each lead's likely web address found 79 more with their own site
  (Uchiko, Nusr-Et, Magnolia Cafe...). Old labels came from one Google result
  matched by name alone.
- `scanner.deep_check()` replaces that: top five Google listings matched by
  phone first, then name within the same state; permanently-closed detection;
  then the business's own likely domain, accepted only if the page shows their
  phone or their name + city. `check_website()` now routes through it, so the
  daily send stage uses it too. `closed` leads go dead.
- `scripts/deep_verify.py --out/--resume/--apply` is the bulk tool. Results
  with the before-state: ~/Projects/restaurant-ai-bot-verify-2026-12-17/.
- **Google caps Text Search at 100 a day for this project** (a quota set in
  Google Cloud, separate from GOOGLE_PLACES_DAILY_BUDGET). The bulk run used
  today's 100. ~400 leads are `unchecked`; `--apply` holds them as `unknown`
  so nothing pitches them. Finish with `--resume` on later days, or raise the
  quota.
- The board call list now shows only `none` / `social_only` leads.
- Not covered: Yelp (403 to automated clients, API needs a paid key) and web
  search engines (DuckDuckGo, Bing, Brave, Yahoo all block or return junk).

## 2026-12-17 — claude (full-site previews for cleared leads)

- Founder asked for "epic" demos for the 12 leads the website check cleared
  that have a phone. New `epic.py`: `epic(page)` upgrades a saved page in
  place, idempotent, facts read from the page itself.
- Adds: cuisine-matched hero + five-photo mosaic (stock, labelled sample),
  full-height dark hero, menu ticker, grouped sample menu (only where the page
  already showed a labelled sample; real menus untouched), statement band,
  rating block that links to Google (no review text is written), directions
  button, footer, scroll reveal (CSS only, reduced-motion guarded).
- Cuisines without a generator profile (soul food, Honduran, Salvadoran, Thai)
  get a fitting label/tagline here, which fixes the generic "Seasonal plates"
  menu Roland's Soul Food and Rustica Hondureña had.
- `scripts/epic_demos.py` (dry run default, `--write`, `--ids`): default set is
  cleared leads with a phone. Applied to 12 on 2026-12-17. Before-state:
  ~/Projects/restaurant-ai-bot-demo-backup-2026-12-17/before-full-site-12.json
- `polish.restyle()` now leaves pages marked `data-epic` alone, so a restyle
  pass cannot put the generic photos back.
- Not done: the pipeline does not upgrade newly cleared leads by itself; run
  the script after `deep_verify.py --apply`.

## 2026-12-17 — claude (lead finder replaced: Google Places Nearby)

- The old finder called LocationIQ, whose key went inactive; zero new leads since 2026-09-13 and
  nothing flagged it. `scanner.scan_area` now uses Google Places Nearby (`_places_nearby`, up to 20
  listings per call with phone, website, status). Budget bucket `google_nearby`,
  `GOOGLE_NEARBY_DAILY_BUDGET` (default 20), separate from the text-search quota verification uses.
- New leads are stored `website_status = 'unknown'`, never `none`: a missing Google website field was
  wrong ~1 time in 7 (see the 2026-12-17 deep check entry). The send stage's `check_website` /
  `deep_check` promotes them to none/social_only/has_site, and only then do they reach the board call list.
  A free own-domain guess runs at discovery, and listings with no phone, closed, chain, or already in the
  table (by phone, or name+city: older leads carry OSM ids) are skipped.
- `daily_scan_sample` only picks categories that have a Google type (`GOOGLE_TYPE`).
- Each call is centred on a random jitter around the area so repeat runs cover new ground
  (Nearby has no paging, 20 max). Probe: 2 calls found 6 genuinely new small businesses.
- Not touched: Twilio is still unconfigured. If it is ever set, `pipeline.py` texts phone-only leads
  automatically once verified; gate that before adding keys.

## 2026-12-17 — claude (verify-first pipeline)

- New stage `pipeline.verify_unknown` runs BEFORE demos are built: the deep website check (`scanner.deep_check`)
  for up to `PIPELINE_VERIFY_LIMIT` (default 80) unverified leads that have a phone, 6 at a time, writing
  none / social_only / has_site (dead) / closed (dead) with compare-and-swap (`db.apply_verification`).
  `unchecked` (Google quota) leaves the lead untouched for tomorrow. Google's real cap for text search is
  100 a day for this project, so stay under it; `GOOGLE_PLACES_DAILY_BUDGET` is only our own ceiling.
- `db.leads_needing_site` now builds demos only for none/social_only leads (no demos wasted on has_site).
- `db.leads_needing_email` no longer returns proposed leads or leads whose notes show hand contact
  (texted / called / emailed / landline). A dry run had listed 12 already-texted leads as "would send".
- `db.write_lock` serializes counter and verdict writes: parallel workers hit SQLITE_BUSY on Turso.
- Each lead in the send stage is wrapped so one failed write cannot abort the run.
- Probe results (real Google, 2026-12-17): of 20 unverified leads, 5 none, 4 social_only, 6 has_site, 1 closed,
  4 unknown. Google Nearby types optician and accountant were rejected (accountant is now "accounting";
  optician is not scanned).

## 2026-12-17 — claude (daily run is dry until the founder approves)

`pipeline.yml` now sends the dry-run header on every run unless the repo variable `PIPELINE_LIVE` is
exactly `true`. The scheduled run still scans, verifies and builds demos at full size; it just sends nothing
and its report (would_send_items) is in the workflow log. Go live: `gh variable set PIPELINE_LIVE --body true`.
