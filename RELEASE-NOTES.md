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
