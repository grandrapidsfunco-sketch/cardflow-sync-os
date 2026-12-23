# Source Registry

Every outside data source Sync OS uses, checked before use. Sources are
interchangeable modules in `research/sources/`; a module is only enabled
after its entry here is filled in. Sync OS is a research/catalog discovery
engine, not a scraper targeting TCGplayer or any single site: no bypassing
CAPTCHA, authentication, access restrictions, or rate limits — a blocked or
unpermitted source means manual review, not a workaround.

## Module registry (V0.5.23) — TCGCSV primary, others gap-fill

**Dustin 2026-12-22: use TCG (TCGCSV feed) for everything — identity +
price primary, same as current CardFlow. Scryfall and every other source
are gap-fill only.** A module is enabled only after its terms
check is recorded here. Stubs fetch nothing.

**Games scope — top ten:** Pokemon, Magic, Yu-Gi-Oh, One Piece, Lorcana,
Digimon, Weiss Schwarz, Flesh and Blood, Star Wars Unlimited, Dragon Ball.
TCGCSV is primary and **enabled for all ten**. Category IDs verified live
from `https://tcgcsv.com/tcgplayer/categories` on 2026-12-22: Magic 1,
YuGiOh 2, Pokemon 3, Weiss Schwarz 20, Flesh & Blood TCG 62, Digimon Card
Game 63, One Piece Card Game 68, Lorcana TCG 71, Star Wars Unlimited 79,
Dragon Ball Super Fusion World 80. "Dragon Ball" defaults to Fusion World
(80, the current game); Dragon Ball Super: Masters (27) is used only when
named explicitly — never guessed. Same TCGCSV terms below apply to every
category; no per-game terms difference.

| Module | Games | Role | Status |
|---|---|---|---|
| TCGCSV (authorized feed) | top ten (all categories verified + wired) | **PRIMARY identity + price** | **enabled for all ten** (terms below) |
| Scryfall API | Magic | gap-fill | **enabled** (terms below) |
| TCGdex | Pokemon | gap-fill | terms-check-required (stub, disabled) |
| YGOPRODeck | Yu-Gi-Oh | gap-fill | terms-check-required (stub, disabled) |
| One Piece catalog (source TBD) | One Piece | gap-fill | terms-check-required (stub, disabled) |
| Lorcana catalog (source TBD) | Lorcana | gap-fill | terms-check-required (stub, disabled) |
| Digimon catalog gap-fill (source TBD) | Digimon | gap-fill | terms-check-required (stub, disabled) |
| Weiss Schwarz catalog gap-fill (source TBD) | Weiss Schwarz | gap-fill | terms-check-required (stub, disabled) |
| Flesh and Blood catalog gap-fill (source TBD) | Flesh and Blood | gap-fill | terms-check-required (stub, disabled) |
| Star Wars Unlimited catalog gap-fill (source TBD) | Star Wars Unlimited | gap-fill | terms-check-required (stub, disabled) |
| Dragon Ball catalog gap-fill (source TBD) | Dragon Ball | gap-fill | terms-check-required (stub, disabled) |
| eBay Browse API | all | lowest Buy It Now + shipping | manual review — no approved production access/keyset configured; never scrape eBay |
| Web search (supported tools) | top ten | discovery gap-fill | disabled until configured |

**Identical pipeline for all top-ten games** (scan fields, data, pricing
rules — Magic is not checked differently than Yu-Gi-Oh or any other game):
1) TCGCSV primary identity+price, exact name/set/number/finish;
2) that game's gap-fill source, only if TCGCSV cannot verify the exact
printing (terms-gated; stubs fetch nothing); 3) manual review, nothing
invented. If TCGCSV verifies, no extra game-specific check runs.
**Only exception: Yu-Gi-Oh search priority is exact printed number first,
then title** (number identifies the reprint) — same verification, order only.
Priority order in code (`research/registry.py`): TCGCSV (10, primary) →
Scryfall (20, Magic gap-fill) → terms-gated stubs (30) → web search (90).

- **TCGCSV:** primary identity + price — full terms below. Never scrape
  TCGplayer itself. TCGplayer is a primary research target via permitted
  routes only — see **TCGPLAYER-RESEARCH.md**.
- **TCGdex / YGOPRODeck / One Piece / Lorcana / Digimon / Weiss Schwarz /
  Flesh and Blood / Star Wars Unlimited / Dragon Ball gap-fill sources:**
  access, rate limits, retention, commercial use, and image rights checked
  + recorded here before enabling. Yu-Gi-Oh exact printed card number
  identifies reprint.
- **Web search:** supported search tools/APIs only, as discovery leads to
  verify against permitted sources — not bulk extraction, no direct
  scraping of sites that forbid it. Disabled until a supported tool is
  configured under its own terms.

## Scryfall API — Magic gap-fill (Phase 3, added 2026-12-22; demoted from primary 2026-12-22, TCGCSV is primary)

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
    `CardFlowSyncOS/0.5.23 (Grand Rapids Fun Co.; catalog lookup)` and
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

## TCGCSV — PRIMARY identity + price feed (Phase 4, added 2026-12-22; primary for both 2026-12-22)

- **What we take:** market/low/mid price (USD) for the exact printing:
  category (Magic 1, YuGiOh 2, Pokemon 3, Weiss Schwarz 20, Flesh and
  Blood 62, Digimon 63, One Piece 68, Lorcana 71, Star Wars Unlimited 79,
  Dragon Ball Fusion World 80; Masters 27 explicit only) → group/set
  (abbreviation or exact set name) → product matched by exact name +
  collector number in `extendedData` → price row matched by `productId` +
  `subTypeName` (finish: Normal/Foil/Holofoil/Reverse Holofoil/…). Product
  URL saved as product-page link. The product `imageUrl` is saved as the
  **original image URL reference, separate from the product-page URL**,
  with rights status "reference only — rights not verified for
  download/store/display". Images are never downloaded, mirrored, or
  re-served on this basis (Dustin image rule, 2026-12-22; see
  TCGPLAYER-RESEARCH.md). Permission honesty: TCGCSV's "implicit"
  permission is from TCGCSV, not documented TCGplayer authorization to
  redistribute — internal research/pricing use, source+date labeled, no
  republishing the feed.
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
    `CardFlowSyncOS/0.5.23 (Grand Rapids Fun Co.; pricing lookup)`,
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
- **Refresh policy (Dustin, 2026-12-22):** default refresh every **48h**,
  configurable **24h / 48h / 72h / 7d / manual-only**. Inside the window
  the saved price is reused with no fetch. Refresh jobs are distributed
  over time, **owned/listed first**, bulk-grouped by set (one bulk feed
  file per set; catalog never re-downloaded for a price update), rate
  limits respected (100ms gap, capped job handout). Refresh unavailable
  → **last known price retained, age shown, flagged stale**. A refreshed
  market price **never auto-revises a live listing price**.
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

## Gap-fill sources not wired yet (2026-12-22)
TCGCSV primary identity+price is enabled for all top-ten games. Extra
gap-fill sources (TCGdex, YGOPRODeck, One Piece/Lorcana/Digimon/Weiss
Schwarz/Flesh and Blood/Star Wars Unlimited/Dragon Ball catalog sources,
web search) stay disabled stubs until their own terms checks are recorded
here. That does not change the primary rules: identical pipeline for
every game, manual review when the exact printing cannot be verified,
nothing invented, no simulated data sent to live CardFlow.
