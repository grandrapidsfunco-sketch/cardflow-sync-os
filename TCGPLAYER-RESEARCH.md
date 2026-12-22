# TCGplayer Data Research — Permitted Methods for Sync OS

Researched 2026-12-22. **TCGplayer is a primary research target for
CardFlow Sync OS.** The goal is to improve TCGplayer data coverage through
permitted methods — authorized feeds, supported search tools, seller
exports, and approved data access — **without bypassing website
restrictions, CAPTCHA, authentication, or rate limits, and without
scraping TCGplayer.** No accounts were created, nothing was signed up for,
and no money was spent for this research.

## Bottom line

TCGplayer does not grant new public API access, and its terms forbid
crawling/scraping without express permission. That does **not** exclude
TCGplayer data. The permitted routes, ranked, are:

| # | Route | What it gives | Status |
|---|---|---|---|
| 1 | **TCGCSV daily feed** | Catalog identity, `productId`, product-page URL, original image URL reference, daily aggregate prices by finish | **In use** (Phase 4 pricing; image reference now saved) |
| 2 | **Seller account exports (Level 4 CSV)** | Official SKU IDs + condition-specific market/low/low-with-shipping/direct-low for exported products | Future: needs Level 4 (51 delivered orders, ≥90% feedback); account was Level 1 on 2026-12-21 |
| 3 | **Ask TCGplayer directly** (partner/API permission + affiliate) | Possible approved API/data access; affiliate tracked product links/commission | Not contacted — needs Dustin's approval to send/apply |
| 4 | **Supported search tools** | Transient discovery of candidate product pages/IDs to verify elsewhere | Discovery only; storage of results restricted by search terms |
| 5 | **Licensed data providers** | Condition prices, SKU resolution, listings/sales, image rights — for a fee, under contract | None signed up; due diligence required (below) |
| — | Scraping, undocumented endpoints, browser harvesting, scraping-by-proxy vendors | — | **Not permitted. Never used.** Blocked/unpermitted = manual review |

## 1. TCGCSV — primary TCGplayer-derived feed (in use)

TCGCSV publishes a once-daily bulk export built from TCGplayer API
responses (categories → groups/sets → products → prices), cached and
served as JSON/CSV. Docs: https://tcgcsv.com/docs · FAQ:
https://tcgcsv.com/faq

**Coverage:**
- **Catalog:** category, set/group (name, abbreviation, published date),
  product (exact name, collector number and other fields in
  `extendedData`, rarity where present). Includes sealed product, so
  singles must be identified by number/rarity fields, not assumed.
- **Product IDs:** `productId` — the printing-level TCGplayer product ID.
  It is **not** the condition/finish/language-specific `skuId` (see gaps).
- **Product page:** `url` — the TCGplayer product-page URL.
- **Images:** `imageUrl` (TCGplayer CDN, e.g.
  `https://tcgplayer-cdn.tcgplayer.com/product/{id}_200w.jpg`) and
  `imageCount`. Sync OS now saves this as the **original image URL
  reference, separate from the product-page URL**, with rights status
  "reference only — rights not verified for download/store/display."
  Images are never downloaded, mirrored, or re-served on this basis.
- **Prices (USD, by `productId` + `subTypeName` finish):** `marketPrice`
  (nullable on low sales), `lowPrice` (lowest listing, no condition, no
  shipping), `midPrice`, `highPrice`, `directLowPrice`.
- **Not included:** condition-specific prices, individual listings,
  seller/shipping data, recent sales, SKU IDs.

**Rules we follow** (from TCGCSV docs): sync at most once/24h, check
`last-updated.txt` first, store locally, backend only, identifying
User-Agent, 100ms between requests, stop on 403/429, >10,000
requests/day may be banned.

**Permission honesty:** TCGCSV's FAQ says permission to use TCGCSV is
"implicit" and no attribution is required. That is permission **from
TCGCSV**; it is not documented proof that TCGplayer authorized
redistribution or commercial reuse of its catalog/pricing/images.
Sync OS therefore: uses TCGCSV as an internal research/pricing feed,
labels the source and feed date on every result, keeps image use
reference-only, and does not republish the feed. Closing this
authorization gap is exactly what route 3 (ask TCGplayer) is for.

**Pricing refresh policy (implemented V0.4.1):** default refresh every
**48 hours**, configurable **24h / 48h / 72h / 7d / manual-only**.
Refresh jobs are distributed over time (never all at once), **owned and
listed cards first**, grouped by set so one bulk feed file refreshes the
whole set — catalog data is never re-downloaded for a price update, and
source rate limits are respected (100ms gap + capped job handout). If a
refresh is unavailable, the **last known price is retained and returned
with its age shown** (dashboard shows e.g. "Market $1.67 (…, 2d old)"),
flagged stale. **A refreshed market price never auto-revises a live
listing price** — listing prices change only with seller approval.

## 2. Seller account exports — official condition/SKU route (Level 4)

TCGplayer's seller Pricing CSV (Level 4 sellers) is the strongest
official route to condition-specific TCGplayer data for our own store:
export from live inventory or filtered catalog selection; fields include
**TCGplayer ID (the SKU number — condition + finish + language
specific)**, product line, set, name, number, rarity, condition,
**TCG Market Price, Direct Low, Low w/ Shipping, Low Price**, quantities.
Import validates and stages before anything goes live; "Add to Quantity"
is a delta, not a total.

**Gaps:** Level 4 requires 51 orders reaching expected delivery date and
≥90% feedback — not available to a new Level 1 account today. Exports
are manual downloads covering exported/filtered products only, fresh as
of export minute, with no catalog image URL (only seller photo URL).
Use stays seller inventory/pricing management; it is not a license to
build a redistributed catalog database. **Next build candidate:** a
seller-CSV importer ready for when the account reaches Level 4, capturing
SKU + condition prices into Sync OS with source/date.

## 3. Official API, partner, and affiliate programs

- **API:** TCGplayer's developer docs state new API access is **no longer
  granted**; existing key holders remain under API terms (approved
  purposes only, confidential non-transferable keys, attribution,
  restrictions including not combining TCGplayer pricing with other
  pricing data and not building a competing service from TCG Content).
  General terms (updated 2023-09-27) claim content/graphics/pricing/card
  databases as TCGplayer property and forbid crawling/scraping/spidering
  without express permission.
- **Affiliate program** (via Impact; docs updated 2026-12-07): tracked
  links to specific products, commission on referred purchases (48-hour
  window, whole cart). It grants links/commission, **not** a catalog or
  pricing API. Whether TCGplayer shares a product catalog feed with
  affiliates through Impact is **unconfirmed** — an open question to ask.
  Affiliate links could later monetize "View on TCGplayer" links from
  known product URLs, with disclosure, if Dustin approves applying.
- **Recommendation:** ask TCGplayer directly, with a concrete CardFlow
  seller-tool use case (exact-printing catalog identity, market price
  display with attribution and link-back, image reference display, no
  competing marketplace), whether API/partner data permission or an
  affiliate catalog feed is available. Plan as if the answer is no;
  nothing was sent or applied for in this research.

## 4. Search-engine indexed product pages (supported search tools)

Supported search can surface TCGplayer product/search pages with set,
number, rarity, listing counts, and market price in snippets. That is a
**discovery/verification lead only**: snippets go stale, conflict across
crawls, and search-provider terms restrict storing/caching results into
a database (e.g. Brave Search API terms bar storing Search Results
beyond transient operational use and bar AI training use; Google
Programmable Search bars non-transitory storage and its JSON API is
closed to new customers). Rule: use search transiently to find a
candidate product URL/ID or confirm existence, then verify and save
facts only from permitted sources (TCGCSV, seller export, official
permission, licensed provider). Never scrape the product page itself.

## 5. Licensed data providers (gap-fillers, contract required)

Providers can fill what TCGCSV cannot — condition prices, SKU
resolution, listings/sales, image rights — but only under a written
license that actually covers CardFlow's commercial use, and only after
verifying how they lawfully obtain TCGplayer data. A vendor selling
access is not proof of authorization; several "TCGplayer API" vendors
are scraping-by-proxy and must be rejected without proof.

Candidates found (prices/terms as published Dec 2026; verify before any
signup — none contacted, no spending):
- **JustTCG** — condition/printing prices, external IDs incl. TCGplayer
  ID; free tier personal/non-commercial, paid plans from ~$19/mo include
  commercial display license; sources not published; prices may not equal
  TCGplayer Market Price; no images hosted.
- **TCG API (tcgapi.dev) / Cardspine / TCGGraph** — claim daily TCGplayer
  prices, product IDs, per-condition data, images; paid tiers roughly
  $10–$100/mo, commercial license only on higher tiers for some. Claims
  (especially broad image-mirroring/redistribution rights) require
  contract and source-authorization verification before reliance.
- **Card Hedge** — catalog/photo matching/comps from auction/marketplace
  sources (not TCGplayer-primary); self-service plans do **not** include
  a commercial license (Enterprise agreement required, price
  unpublished). Dustin put Card Hedge on hold 2026-12-18; not a
  TCGplayer-coverage solution.

**Due-diligence questions for any provider:** Are you authorized by
TCGplayer/eBay/game publishers to collect and sublicense this data?
Which fields are licensed for display, storage, derived analytics,
showing to CardFlow users, image mirroring, and retention after
cancellation? ProductId and skuId included? Condition/printing/language
granularity? Update frequency and source timestamp? Rate limits,
overage, SLA, total price, attribution, termination/deletion duties?
How are listings/sales obtained without violating marketplace terms?

## Image URL requirement (Dustin, 2026-12-22) — implemented

Every catalog record **attempts an original image URL from a permitted
source**, saved **separate from the product-page URL**
(`original_image_url` vs `product_page_url`), verified against the
**exact card, set, collector number, language, and artwork** where the
source states them; a product-page URL passed off as an image, or a
wrong-language/wrong-artwork image, is rejected and flagged, never used.
A verified reference is **reused** (no repeat search; a missing image is
retried after 7 days). **Broken links are checked** (HEAD/ranged GET, no
download) and **recovered** by re-researching permitted sources; if no
replacement exists the record is marked broken + manual review rather
than keeping a dead URL as verified. **Download/store/display of the
image itself only where rights permit** — default is reference-only with
rights status saved. References are returned to CardFlow as their own
fields. Implemented in `research/images.py` + orchestrator; TCGCSV
pricing results now carry the TCGCSV `imageUrl` reference separately
from the product URL. Scryfall Magic records carry language + artwork ID
for verification.

## Gaps that remain

- No new official API access; affiliate catalog feed unconfirmed.
- TCGCSV authorization chain from TCGplayer is undocumented (see above).
- No SKU IDs, condition prices, listings, sales, or shipping in TCGCSV.
- Image display rights unconfirmed for TCGplayer CDN URLs — reference
  only until permission or a licensed provider covers display.
- Seller CSV unavailable until Level 4, then manual/filtered only.
- Search snippets stale + storage-restricted; discovery only.
- Prices can be null (low sales) or ~24h old; `extendedData` fields vary
  by game; sealed vs single must be distinguished; product IDs can be
  superseded — conflicts flag for review, never silently overwrite.

## Recommendation / next steps (Dustin's choice)

1. **Keep TCGCSV primary** for TCGplayer-derived catalog identity,
   productId, product URL, image-URL reference, and aggregate prices,
   labeled honestly, 48h refresh policy as implemented.
2. **Build the Level 4 seller-CSV importer** so SKU + condition prices
   flow in the day the account qualifies.
3. **Draft a TCGplayer permission/affiliate inquiry** for Dustin to
   approve and send; apply for affiliate only if he wants tracked links.
4. **Shortlist one licensed provider** for condition/SKU/image gaps,
   due diligence first, signup/spending only with Dustin's approval.
