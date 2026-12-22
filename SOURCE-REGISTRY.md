# Source Registry

Every outside data source Sync OS uses, checked before use. Sources are
interchangeable modules in `research/sources/`; a module is only enabled
after its entry here is filled in. Sync OS is a research/catalog discovery
engine, not a scraper targeting TCGplayer or any single site: no bypassing
CAPTCHA, authentication, access restrictions, or rate limits — a blocked or
unpermitted source means manual review, not a workaround.

## Module registry (V0.4.0)
| Module | Games | Status |
|---|---|---|
| Scryfall API | Magic | **enabled** (terms below) |
| TCGCSV (authorized feed) | Pokémon/Magic/Yu-Gi-Oh/One Piece | **enabled for pricing** (terms below) |
| eBay Browse API | all | manual review — no approved production access/keyset configured; never scrape eBay |
| TCGdex | Pokémon | terms-check-required |
| YGOPRODeck | Yu-Gi-Oh | terms-check-required |
| Web search (supported tools) | all | disabled until configured |

- **TCGCSV:** enabled for pricing in Phase 4 — full terms below. Never
  scrape TCGplayer itself.
- **TCGdex / YGOPRODeck:** public API candidates. Access, rate limits,
  retention, commercial use, and image rights checked + recorded here
  before enabling. Yu-Gi-Oh exact printed card number identifies reprint.
- **Web search:** supported search tools/APIs only, as discovery leads to
  verify against permitted sources — not bulk extraction, no direct
  scraping of sites that forbid it. Disabled until a supported tool is
  configured under its own terms.

## Scryfall API — Magic: The Gathering catalog (Phase 3, added 2026-12-22)

- **What we take:** card identity only — name, set code/name, collector number,
  finishes, rarity, release date, language, Scryfall/oracle/TCGplayer IDs,
  image URL reference. **No prices** (pricing is Phase 4, separate rules).
- **Endpoint:** `GET https://api.scryfall.com/cards/{set}/{number}` — exact
  printing by set code + collector number. No search scraping, no bulk harvest.
- **Terms checked 2026-12-22:**
  - Rate limits: https://scryfall.com/docs/api/rate-limits — hard limits:
    `/cards/search|named|random|collection` 2/sec (500ms), `/cards/manifest`
    10/minute, **all other methods 10/sec (100ms)**. Our endpoint is in the
    10/sec class; we enforce a 100ms minimum gap between calls.
  - HTTP 429 = access limited 30 seconds; ignoring it can get the app banned.
    We stop and report, never retry through a 429.
  - Cache downloaded data at least 24 hours (their ask). Verified permanent
    catalog facts are cached in local SQLite and reused, not refetched.
    Prices update once/day on their side — another reason not to refetch.
  - Rapid mass lookups must use their daily bulk-data files, not the API.
    We do one exact lookup per job; if volume ever grows, switch to bulk.
  - Access help: https://scryfall.com/docs/faqs/i-m-having-trouble-accessing-the-scryfall-api-or-i-m-blocked-17
    — identifying `User-Agent` required (generic library defaults flagged),
    `Accept` header required, HTTPS + TLS 1.2+. We send
    `CardFlowSyncOS/0.3.1 (Grand Rapids Fun Co.; catalog lookup)` and
    `Accept: application/json;q=0.9,*/*;q=0.8`.
  - Terms of Service: https://scryfall.com/docs/terms — data is for building
    Magic software/research/community content; do not simply repackage,
    republish, or proxy Scryfall data, and do not paywall access to it.
    CardFlow adds its own value (inventory, listing, shipping); the catalog
    cache is internal working data, not a republished Scryfall mirror.
- **Images:** URL reference only, stored with rights status
  ("not downloaded/redistributed; Wizards of the Coast IP via Scryfall").
  We never download, save, crop, watermark, or re-serve card images.
  Any future display follows Scryfall image terms (whole card, unaltered).
- **Accuracy rules:** exact name + set code + collector number + finish must
  all agree. Name mismatch or unavailable finish = conflict flagged for
  review, no substitute printing/finish, nothing invented. Printings are
  separate rows (finish included in the internal ID). A changed field on
  refresh is logged to `catalog_conflicts`; the verified cached value wins
  until a human resolves it.
- **Attribution:** results carry `source: Scryfall API`, the Scryfall card
  URL, collection date, and confidence.

## TCGCSV — market pricing feed (Phase 4, added 2026-12-22)

- **What we take:** market/low/mid price (USD) for the exact printing:
  category (Magic 1, YuGiOh 2, Pokemon 3, One Piece 68) → group/set
  (abbreviation or exact set name) → product matched by exact name +
  collector number in `extendedData` → price row matched by `productId` +
  `subTypeName` (finish: Normal/Foil/Holofoil/Reverse Holofoil/…). Product
  URL saved as source link. Image URLs are **not** taken or redistributed.
- **Endpoints:** `https://tcgcsv.com/last-updated.txt`,
  `/tcgplayer/{categoryId}/groups`,
  `/tcgplayer/{categoryId}/{groupId}/products`,
  `/tcgplayer/{categoryId}/{groupId}/prices`. JSON `{success, errors, results}`.
- **Terms/guidelines checked 2026-12-22:**
  - Docs: https://tcgcsv.com/docs — updated exactly once per day; sync at
    most once every 24 hours; check `last-updated.txt` first and only sync
    if newer; store responses locally and operate on the stored copy;
    don't re-request fresh multiple times a day; don't call from
    user-facing apps (backend/server-side only — Sync OS is a local
    backend, dashboard reads our own cache); custom identifying
    User-Agent required (generic/missing may be blocked); include
    100ms sleep between requests or IP throttled 10 minutes; more than
    10,000 requests/24h may be banned; price archives have extra
    restrictions (we don't use archives). We send
    `CardFlowSyncOS/0.4.0 (Grand Rapids Fun Co.; pricing lookup)`,
    enforce 100ms gap, cache feed files locally 24h, stop on 403/429.
  - FAQ: https://tcgcsv.com/faq — "How do I get permission to use
    TCGCSV? You don't. Permission is implicit." No attribution rules
    (a thank-you link appreciated — this registry is that record).
    Individual listings/sales are not available; lowPrice is the closest
    approximation to lowest listing (sans condition, no shipping).
  - Format notes from docs: prices USD; join on `productId` + `subTypeName`;
    `marketPrice` nullable (low sales volume → null; we flag manual
    review, never invent); `lowPrice` excludes shipping and condition.
- **Condition rule (important):** TCGCSV market price is **not**
  condition-specific — docs say it roughly centers on Near Mint/Lightly
  Played for newer cards, and can settle on played copies for older cards.
  Sync OS therefore returns it only for Near Mint (or unspecified,
  labeled with that basis), and flags every other condition for manual
  review. A Near Mint price is never substituted for another condition.
- **Reuse/stale:** saved price reused up to 7 days with no fetch (source +
  feed date + collection date saved). Older than 7 days → refresh; if
  refresh fails, old price returns plainly flagged **stale**.
- **Exactness:** ambiguous set/product, unavailable finish, empty market
  price, or missing set/number = manual review. No substitute printing,
  finish, or condition. Nothing invented.

## eBay lowest Buy It Now + shipping — manual review (Phase 4)

- The authorized route is eBay's Browse API (`buyingOptions:{FIXED_PRICE}`,
  sort by price+shipping), which needs approved production access + a
  developer keyset (Buy APIs are partner-gated in production). No such
  access is configured for Sync OS, and eBay's User Agreement bans
  automated scraping without permission.
- Until Dustin approves/configures Browse API access, every result flags
  eBay price as **manual review**. We never scrape eBay.

## Not sources (yet)
Pokémon, Yu-Gi-Oh, One Piece **catalog** lookups are still simulated and
labeled as such until a catalog module is enabled for that game. Their
**prices** are real via TCGCSV when the exact printing/finish matches.
