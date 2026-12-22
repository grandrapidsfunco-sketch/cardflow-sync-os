# V0.4.1 Alpha — TCGplayer research + image refs + 48h pricing (2026-12-22)

- **TCGPLAYER-RESEARCH.md**: permitted TCGplayer routes ranked — TCGCSV
  feed (in use), Level 4 seller CSV (future), direct permission/affiliate
  ask, supported-search discovery, licensed providers with due-diligence
  questions. No scraping/bypass; no accounts/signups/spending.
- **Image references**: every catalog record attempts an original image
  URL from a permitted source, separate from product-page URL, verified
  exact card/set/number/language/artwork, reused when verified,
  broken-link check + recovery, reference-only unless rights permit
  download/store/display, returned to CardFlow (`research/images.py`).
  TCGCSV results now carry the image URL reference too.
- **Pricing refresh**: default 48h, configurable 24/48/72h/7d/manual;
  distributed refresh jobs, owned/listed priority, bulk set feed files,
  rate caps, unavailable refresh keeps last price with age shown
  (dashboard), no catalog re-download on price update, never auto-revise
  live listing prices.
- Tests: new `tests/test_images_pricing_refresh.py`; all prior suites pass.

# V0.4.0 Alpha — Phase 4: TCGCSV pricing (2026-12-22)

- Real market prices via the **TCGCSV authorized daily feed** (never
  scraping TCGplayer). Terms checked 2026-12-22 and recorded in
  `SOURCE-REGISTRY.md`: permission implicit (FAQ), sync once/24h,
  check last-updated.txt first, store locally, backend only, custom
  User-Agent, 100ms between requests, stop on 403/429.
- Exact printing only: game category → set (code or exact name) → product
  by exact name + collector number → price by productId + finish
  (Normal/Foil/Holofoil/Reverse Holofoil/…). Ambiguous/missing/unavailable
  finish/empty market price = manual review, nothing invented, no
  substitute printing or finish.
- **Condition honesty:** the feed's market price has no condition split
  (centers roughly Near Mint/Lightly Played). Returned for Near Mint only,
  with that basis stated; every other condition flags manual review.
  A Near Mint price is never substituted.
- **7-day reuse:** saved price (source + feed date + collection date)
  reused up to 7 days with no fetch. Older refreshes; failed refresh
  returns the old price plainly flagged STALE.
- **eBay lowest Buy It Now + shipping:** manual review flag on every
  result — Browse API needs approved production access + keyset, none
  configured; eBay is never scraped.
- Dashboard shows Market $ + source (+ saved price / STALE / manual
  review). One-click start unchanged. Still isolated test queue, no
  production writes, CardFlow rules untouched.
- Live sample 2026-12-22: Lightning Bolt M10 #146 Normal market $1.67
  (feed 2026-12-21), Foil $12.50 separate. Demo Pikachu SVI 049/198 was
  not found in that TCGCSV set and correctly flagged manual review.
- Tests: new `tests/test_phase4.py` (recorded live fixture: exact price,
  foil separate, condition rule, manual paths, 7-day reuse zero-fetch,
  stale flag, dashboard wiring) plus all prior suites pass.
- Update: download ZIP from GitHub, replace files, double-click
  START-CARDFLOW-SYNC-OS.bat. Rollback: delete folder; production untouched.

# V0.3.1 Alpha — Phase 3 clarification: general research engine (2026-12-22)

- Per Dustin's clarification: Sync OS is an independent AI-assisted web
  research / catalog discovery engine with interchangeable source modules —
  not a scraper targeting TCGplayer or any single site, and not limited to
  Scryfall.
- New `research/` framework: source plugin interface (name, games,
  permitted-use notes, status, priority, `lookup(request) -> candidates`),
  registry, and orchestrator — cache-first (no repeat searches), sources in
  priority order, candidates compared, exact-printing verification
  (name/set/number/finish), conflicts flagged to a review table, answers
  saved with source + collection date + permissions, manual-review queue
  when no permitted source verifies. Blocked/rate-limited sources are
  reported, never bypassed (no CAPTCHA/auth/rate-limit workarounds).
- Scryfall converted into the first enabled module (same verified Magic
  lookup, terms, and image-URL-only rule as V0.3.0).
- Registered stubs, disabled pending terms checks recorded in
  SOURCE-REGISTRY.md: TCGCSV (authorized feed only, never TCGplayer
  scraping), TCGdex, YGOPRODeck, web search (supported tools only,
  disabled until configured). Stubs fetch nothing.
- Existing CardFlow recognition/pricing/inventory rules untouched; still
  isolated test queue, no production writes. One-click start unchanged.
- Tests: new `tests/test_research.py` (plugin swap/priority, multi-source
  agree+conflict, cache reuse, exact-printing rejection, manual-review
  path, blocked source, stub registry, Scryfall-via-engine) plus all prior
  suites pass.
- Update: download ZIP from GitHub, replace files, double-click
  START-CARDFLOW-SYNC-OS.bat. Rollback: delete folder; production untouched.

# V0.3.0 Alpha — Phase 3: first real catalog source (2026-12-22)

- Scryfall API for Magic: exact name + set code + collector number + finish.
- Local catalog cache (SQLite): verified printings reused, never refetched.
  Printings separate by finish. Conflicts flagged, cached value kept.
- Unknown card / wrong name / unavailable finish: honest not-found/conflict,
  no substitute, nothing invented. No prices in this phase.
- Rate limit honored (100ms gap, identifying User-Agent, stop on 429).
  Images: URL reference + rights status only. See SOURCE-REGISTRY.md.
- Other games still simulated and labeled. One-click start unchanged.
- Update: download ZIP from GitHub, replace files, double-click
  START-CARDFLOW-SYNC-OS.bat. Rollback: delete folder; production untouched.

# Release Notes — V0.2.1 Alpha (Phase 2, one-click start)
- **No more admin key to invent/remember/type.** Double-click
  `START-CARDFLOW-SYNC-OS.bat`: it generates a private local test key file
  (`local_test_key.txt`, gitignored), starts the isolated test server
  minimized/background, registers this computer (re-registers automatically
  if the saved token is rejected), starts Sync OS, opens the dashboard.
  Safe to run again — reuses what's already running.
- Stale old test server (different key) is detected and explained in plain
  words instead of a bare HTTP 401.
- `submit-test-job.bat` also needs no key typing anymore.
- Production security unchanged: hashed revocable device tokens, limited
  scopes; the local key file is test-only and never leaves the computer.
- Tests: Phase 1 + Phase 2 + new one-click start suite all pass.

# Release Notes — V0.2.0 Alpha (Phase 2)
- Isolated test queue server (`test_server.py`, simulated cloud) with device
  registration, hashed revocable device tokens, limited scopes
  (heartbeat/poll/result), admin-only submit/register/revoke/stats, dedupe,
  claim ownership, HTTPS-ready (TLS cert env or reverse proxy).
- Sync OS client polls the test server every 5s, processes jobs (simulated
  catalog), posts results back; connection/last-sync on dashboard.
- Dashboard is plain numbers now: jobs waiting/done/failed, uptime,
  connection, last sync, recent jobs table, activity. Raw JSON block removed.
- `register_device.py` (one-time setup, token saved locally, admin key not
  saved) and `submit_test_job.py` helpers; `start-test-server.bat`.
- Proposed Supabase SQL in `sql/001_sync_os_phase2.sql` + `COPY-PASTE-SQL.md`
  (sync_devices/lookup_jobs/lookup_results, RLS on, no direct-access
  policies). NOT run anywhere. Production needs Dustin approval.
- Tests: Phase 1 + Phase 2 suites pass (auth reject/revoke/dedupe/roundtrip).
- Known limitations: test server is a local stand-in, not CardFlow/Supabase;
  simulated catalog (3 test cards); no real pricing/catalog/image sources.
- Rollback: delete folder; no production system touched.
- Next: Phase 3 catalog research (one permitted source) after Dustin approves;
  production integration is a separate approval (deploy + SQL).
