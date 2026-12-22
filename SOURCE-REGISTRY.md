# Source Registry

Every outside data source Sync OS uses, checked before use. Sources are
interchangeable modules in `research/sources/`; a module is only enabled
after its entry here is filled in. Sync OS is a research/catalog discovery
engine, not a scraper targeting TCGplayer or any single site: no bypassing
CAPTCHA, authentication, access restrictions, or rate limits — a blocked or
unpermitted source means manual review, not a workaround.

## Module registry (V0.3.1)
| Module | Games | Status |
|---|---|---|
| Scryfall API | Magic | **enabled** (terms below) |
| TCGCSV (authorized feed) | Pokémon/Magic/Yu-Gi-Oh/One Piece | terms-check-required |
| TCGdex | Pokémon | terms-check-required |
| YGOPRODeck | Yu-Gi-Oh | terms-check-required |
| Web search (supported tools) | all | disabled until configured |

- **TCGCSV:** TCGplayer-related data only through the existing authorized
  feed files CardFlow already uses; never scrape TCGplayer. Feed terms,
  retention, and image rights to be re-confirmed here before enabling.
  Pricing stays under CardFlow's existing rules (Phase 4).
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

## Not sources (yet)
Pokémon, Yu-Gi-Oh, One Piece lookups are still **simulated and labeled as
such** in results, and flagged for manual review by the research engine
until a module above is enabled for that game.
