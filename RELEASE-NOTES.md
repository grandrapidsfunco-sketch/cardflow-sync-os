# V0.5.26 Alpha — Holo catalog research fix (2026-12-28)

- **Pokémon Holo catalog-gap jobs verify again:** the research finish
  check now treats the app's `Holo` and the feed's `Holofoil` as the
  same physical finish, matching the pricing lookup. Reverse Holo
  remains a different finish.
- **Cloud-first saved cards:** CardFlow V0.12.678 keeps submitted and
  saved-card missing information and price refresh in the cloud.
  Sync OS remains catalog-gap research that fills the cloud catalog.
- **PC update still required:** this fix reaches Dustin's computer
  only after Sync OS is updated to V0.5.26 Alpha there. The CardFlow
  server deploy alone does not change the installed PC program.

# V0.5.25 Alpha — Cards processed today tile (2026-12-23)

- **New Jobs tiles:** Cards processed today + Jobs done today, beside lifetime Total cards processed. Today counts reset at midnight Eastern (America/New_York), persist across restart/update, and restore from CardFlow server today-counts when higher. Lifetime totals never reset.
- Server side CardFlow V0.12.450: true 20%-per-day set slice, queue cap 2,000 cards, refill runs max 500.

# V0.5.24 Alpha — Six games counted + totals restore (2026-12-22)

- **Lorcana, Digimon, Weiss Schwarz, Flesh and Blood, Star Wars
  Unlimited, Dragon Ball get real numbers:** CardFlow V0.12.440 counts
  them from the TCGplayer information feed in the background
  (resumable, smallest games first). While a game is still being
  counted its row shows the count so far with a "(counting…)" label,
  never a finished-looking total.
- **Local totals restore from CardFlow:** a fresh Sync OS folder no
  longer shows Jobs done / Total cards processed at zero when
  CardFlow already has the work. Tiles restore from the server
  totals and never go backwards.

# V0.5.23 Alpha — Update-now dashboard lockout fix (2026-12-22)

- **No more token lockout after Update now:** the restart helper now
  relaunches Sync OS and reopens the dashboard with its private link
  by itself once the new version answers. The already-open tab also
  remembers the token before restarting and refreshes itself when
  the new version is up - no hunting for the START file.
- **Browser remembers the private link** (local storage for this
  browser profile), so bookmarks and new tabs keep working after an
  update instead of asking for the token again.
- **Plain recovery words if a tab ever asks:** Update now did not
  remove the START file; press the Windows key, type
  START-CARDFLOW-SYNC-OS.bat, and click the result.
- Pairing, database, logs, catalog cache, and the dashboard token
  file are still kept across the update; nothing about jobs/pricing
  changes in this version.
- Get it the normal way: dashboard Update card -> Check for update -> Update now.
  (If the V0.5.22 tab is already locked, open START once via Windows
  search as above, then update - this version prevents a repeat.)

# V0.5.22 Alpha — Security audit fixes (2026-12-22)

- **Dashboard locked to you:** the local dashboard now needs its private
  token (START opens it automatically with the private link - nothing to
  type; always open from START-CARDFLOW-SYNC-OS.bat, not an old bookmark).
  Other websites can no longer pause Sync OS, add jobs, download the log,
  or trigger an update. Host/Origin checks block DNS-rebinding/CSRF.
- **Token only to real CardFlow:** the pairing code/device token are sent
  only to https://cardflow-beta-production.up.railway.app exactly; any
  other configured address (or a redirect) is refused before sending.
- **Safer updates:** an update ZIP must be strictly newer than installed
  (no downgrade/same version), match the version Check showed, pass
  download/ZIP/file size caps and path checks, and only one update runs
  at a time. Pairing, database, logs, and the dashboard token are kept.
- **Catalog refresh lock:** Refresh now and the background refresh can no
  longer race/overwrite each other.
- **Stale prices stay honest:** a price past its refresh window is flagged
  stale with its original collected date preserved (top-level
  price_stale/price_collected_date too); a failed refresh never re-dates it.
- Version numbers aligned everywhere at 0.5.22.
- Get it the normal way: dashboard Update card -> Check for update -> Update now.

# V0.5.21 Alpha — Catalog Refresh now waits for the recount (2026-12-22)

- **Refresh now** waits for CardFlow's forced recount and returns the new
  numbers (before, the page reloaded instantly with the old numbers).
- Get it the normal way: dashboard Update card -> Check for update -> Update now.

# V0.5.20 Alpha — Catalog Refresh now button (2026-12-22)

- **Refresh now** button next to the Catalog data title: forces a fresh catalog count from CardFlow right away (bypasses the 15-minute stats cache) so the vs-yesterday comparison updates immediately instead of waiting for the daily refresh.
- Needs CardFlow V0.12.434 on the server for the forced recount; older server still returns cached stats.
- Get it the normal way: dashboard Update card -> Check for update -> Update now.

# V0.5.19 Alpha — Downloadable complete activity log (2026-12-22)

- Dashboard top now shows the original CardFlow logo with Sync OS text beside it.
- Activity card moved directly below the Catalog data card, with a **Download complete activity log** button. Screen still shows latest 20 lines; the download is every saved activity line on this computer, oldest first, as one text file (plus any plain .log files next to the app).
- Existing saved log is kept: activity lives in the local database, and dashboard updates already preserve the database and .log files — updating to this version does not clear history.
- Get it the normal way: dashboard Update card -> Check for update -> Update now.

# V0.5.17 Alpha — Stability bundle (2026-12-22)

- Claims 2,000 cards/poll, 24 workers, any work -> next chunk immediately, empty queue re-polls in 0.5s.
- Progress log every 5s with card counts. Server: deep 10k prefill, unique refill cycle (no 10-min stall), stats use import totals for six new games.

# V0.5.16 Alpha — Deadlock watchdog (2026-12-22)

- A hung card lookup can no longer freeze a whole chunk: 120s watchdog flags stuck cards for human check and moves on; progress logged every 15s.
- Feed downloads are single-flight per set (no 16-way duplicate fetch/DB pile-up); database schema setup runs once, not on every lookup.
- Restart safety: a second copy exits plainly instead of disturbing the running one; interrupted set jobs are requeued by CardFlow, never run as a single card.
- Result sends time out at 45s with per-chunk activity logs.

# V0.5.15 Alpha — One-click Update tab (2026-12-22)

- Dashboard Update card: auto-checks GitHub on load, Check for update + Update now buttons.
- Update downloads GitHub ZIP, backs up current version to backups/, replaces code only, keeps pairing config/token, database, cache, logs, then restarts itself.
- Bad download or failed install rolls back from backup automatically. No more manual ZIP/extract after this version.

# V0.5.14 Alpha — Human-check label fix (2026-12-22)

- Set results no longer overwritten as human-check; Yu-Gi-Oh edition matching fixed.

# V0.5.13 Alpha — Jobs tab: jobs + cards (2026-12-22)

- Dashboard Jobs section: Jobs waiting, Jobs done, Cards waiting (inside those jobs), Total cards processed.
- One job can be a whole set; cards count every card inside. Totals saved on the PC, keep counting across restarts.
- Recent jobs label set jobs with set name + card count.

# V0.5.12 Alpha — Set-level jobs (2026-12-22)

Whole set in one job (up to 200 gap cards), matched from cached feed, one bulk result. Ambiguous cards flagged human-check. Per-card jobs unchanged.

# V0.5.10 Alpha — Catalog card never blanks (2026-12-22)

- Last good catalog totals saved on the PC and shown instantly on restart/refresh.
- Blank, zero, or partial refreshes never replace good totals; dashboard table never blanks.
- CardFlow V0.12.402: stats merge never downgrades, seeds from saved snapshot after restart, partial counts keep last good.

# V0.5.9 Alpha — continuous chunks (2026-12-22)

- Fix idle after one 100 chunk: bulk result waits 120s, never retries one-by-one on timeout.
- Full chunk polls next chunk immediately until queue empty; dashboard shows Working on N jobs.
- CardFlow V0.12.400 applies bulk catalog writes in parallel and refills after each result.

# V0.5.8 Alpha — 100 at a time (2026-12-22)
- Claims 100 jobs per cycle, looks up 16 at a time, sends all results in one bulk request.
- External source rate-limit locks unchanged (100ms gap); parallelism speeds local/cache work.
- CardFlow V0.12.399 poll/result limits raised to 100.

# V0.5.7 Alpha — Catalog totals never zero (2026-12-22)
- A game that times out while counting keeps its last good totals (marked 'last count'); a game never counted shows 'Counting…'.
- All games total only shows when every game is known — no more partial sums like 36,505.
- CardFlow V0.12.396 retries each game once and never saves a snapshot with zeroed games.

# V0.5.5 Alpha — Catalog totals load fast (2026-12-22)
- Dashboard no longer waits on CardFlow for catalog totals: fetched in background, last good totals kept, plain retry note, auto-retry.
- CardFlow V0.12.393 caches stats server-side (5 min) and counts in background; poll warms the cache.

# V0.5.3 Alpha — Poll + Magic matching fix (2026-12-22)

- Catalog jobs that carried the full set name now match the TCG feed (name or code, plus group id).
- Longer wait for CardFlow answers, automatic retry with back-off, plain activity wording.

# V0.5.2 Alpha — Catalog data on dashboard (2026-12-22)

- Dashboard shows CardFlow catalog per game + overall: total cards, photo %, price %, gaps left, jobs waiting/done, next daily missing check and next price refresh (48h default).
- Daily snapshot: yesterday vs today change (+/-) per game and overall.
- No batch cap/throttle on CardFlow side; results write into catalog photo/price (overlay if direct write unavailable). Listing prices never auto-changed.

# V0.5.1 Alpha — All top-ten games on the same TCG rules (2026-12-22)

- **All ten enabled:** TCGCSV primary identity + price wired for Pokemon
  (3), Magic (1), Yu-Gi-Oh (2), One Piece (68), Lorcana (71), Digimon
  (63), Weiss Schwarz (20), Flesh and Blood (62), Star Wars Unlimited
  (79), Dragon Ball (80, Fusion World; Masters 27 only when named
  explicitly). Category IDs verified live from the feed's categories
  endpoint 2026-12-22. No game says "not wired yet" anymore.
- **Same rules every game:** identical exact name/set/number/finish
  pipeline, Near Mint price basis, 48h refresh, manual review instead
  of guessing. Only exception remains Yu-Gi-Oh number-first search order.
- **Finish words translate per game:** Lorcana Foil = Cold Foil, Dragon
  Ball Foil = Holofoil, Flesh and Blood Normal/Foil map to its edition
  subTypes (Unlimited default, exact edition names accepted). No
  substitute printing/edition is silently used.
- **Feed name/number cleanup, all games:** redundant numeric name
  suffixes ("Charizard ex - 125/197", "Monkey.D.Luffy (003)") and
  trailing rarity tokens in numbers ("BT1-001 R") normalize the same
  way for every game; variant words (Parallel/SP/Marvel) stay distinct.
- **Dashboard plain:** every game row reads the same — "Same for every
  game: TCG feed card info - on" / "TCG feed price - on".
- Extra gap-fill sources remain disabled stubs pending their own terms
  checks; primary rules are unaffected.
- Live sample verified one real card per game (identity + price):
  Charizard ex OBF, Lightning Bolt M10, Dark Magician CT13 Limited,
  Monkey.D.Luffy OP01, Hades Lorcana Cold Foil, Yokomon Digimon,
  Fiona Frost Weiss Schwarz, Alpha Rampage Flesh and Blood, Energy
  Conversion Lab Star Wars Unlimited, Whis Dragon Ball Fusion World.
- Update: close black windows, download ZIP from GitHub, replace files,
  double-click START-CARDFLOW-SYNC-OS.bat. Pairing is remembered.

# V0.5.0 Alpha — Live CardFlow connection + TCGCSV primary + top-ten games (2026-12-22)

- **Live by default:** double-click `START-CARDFLOW-SYNC-OS.bat`; first run
  asks plainly for the pairing code from CardFlow More/Admin settings
  (typed once), pairs against
  `https://cardflow-beta-production.up.railway.app/api/sync-os/pair`,
  saves the device token in gitignored `sync_os_live_config.json`, then
  polls live (`/api/sync-os/heartbeat|poll|result`, Bearer token; poll
  `{job|null}`, result `{job_id, result}`). Later runs: no typing.
  No manual admin keys. Friendly errors: wrong/expired code (retry with a
  fresh code, 3 tries), tables not set up yet (503, plain words, code not
  used up), unreachable, rejected sign-in (re-pair).
- **Isolated test mode kept:** `START-TEST-MODE.bat` /
  `python start_all.py --test` / `SYNC_OS_MODE=test`. Modes refuse to mix.
  Live results never contain simulated demo data.
- **TCG primary:** TCG (TCGCSV feed) is primary for identity + price for
  every game, same as current CardFlow (`pricing.lookup_identity` +
  `lookup_price`, priority 10). Scryfall is Magic gap-fill only (20);
  all other sources gap-fill stubs (30), web search (90).
- **Top-ten games, identical pipeline:** Pokemon, Magic, Yu-Gi-Oh,
  One Piece, Lorcana, Digimon, Weiss Schwarz, Flesh and Blood,
  Star Wars Unlimited, Dragon Ball. Same scan/data/pricing process for
  all — Magic is not checked differently than Yu-Gi-Oh; if TCGCSV
  verifies the exact printing, no extra game-specific check runs.
  **Only exception: Yu-Gi-Oh number-first search priority** (exact printed
  number, then title). TCGCSV category wired for Pokemon/Magic/Yu-Gi-Oh/
  One Piece; other six need category+terms verification next (Dragon
  Ball: confirm game/category) and flag manual review until wired.
  Gap-fill modules (TCGdex, YGOPRODeck, One Piece, Lorcana, Digimon,
  Weiss Schwarz, Flesh and Blood, Star Wars Unlimited, Dragon Ball)
  are terms-gated disabled stubs that fetch nothing.
- Dashboard: live connection status, top-ten games/settings table,
  identical-pipeline note. Registry/settings wording updated
  (`SOURCE-REGISTRY.md`, dashboard, `cardflow_live.GAMES/PIPELINE`).
- Tests: new `tests/test_live.py` (mock live server: pairing prompt +
  retry, saved-pairing reuse, blank cancel, 503/wrong-code friendly
  errors, heartbeat/poll-null/job/result contract, no simulated data
  live, TCGCSV-primary identity fixture, primary-wins/no-extra-check,
  top-ten scope + stubs, Yu-Gi-Oh number-first order-only) plus all
  prior suites pass.
- Update: download ZIP from GitHub, replace files, close old Sync OS
  windows, double-click START-CARDFLOW-SYNC-OS.bat, type pairing code once.
  Rollback: close windows, delete folder, remove device in CardFlow.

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
