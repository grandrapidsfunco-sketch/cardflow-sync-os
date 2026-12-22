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
