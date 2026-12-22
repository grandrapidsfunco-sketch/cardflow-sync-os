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
