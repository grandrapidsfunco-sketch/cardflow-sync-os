# CardFlow Sync OS — V0.2.0 Alpha (Phase 2)

Phase 2 test connection. Sync OS on your computer talks to an **isolated test
queue server** (`test_server.py`, simulated cloud) using its own revocable
device token. **Not connected to live CardFlow.** No production database
writes, no scraping, no marketplace changes.

## Update from V0.1.0 (Windows)
1. Download the new ZIP (GitHub green **Code** → **Download ZIP**, or the
   `CardFlow-Sync-OS-V0.2.0-Alpha.zip` file) and unzip it.
2. Optional: copy your old `sync_os.db` into the new folder to keep Phase 1
   jobs (it upgrades itself).
3. Python is already installed from Phase 1. Nothing else to install.

## Try the test connection (two windows)
**Window 1 — test server** (simulated cloud; later this role is CardFlow's server):
double-click `start-test-server.bat`, type an admin key you make up
(long/random, remember it), keep the window open.

**Window 2 — double-click `setup-and-start.bat`.** That's it, no typing
commands. First time only, it registers this computer (type the same admin
key, typing is hidden — normal) and saves this device's own token in
`sync_os_config.json`. **Keep that file private — never share it or put it
on GitHub.** The admin key is not saved on the device. Every time after
that, the same button just starts Sync OS. Keep the window open.

Open http://localhost:8765 — plain dashboard: jobs waiting / done / failed,
connection status, last sync, recent jobs, activity. No raw code block.

Send a test job: double-click **`submit-test-job.bat`** (asks for the admin
key). Within a few seconds Sync OS picks the job up, processes it
(simulated catalog), and sends the result back.

Phase 1 still works too: **Add simulated jobs** on the dashboard.

## Security shape (same as planned production)
- Admin/service key: registers/revokes devices, submits jobs. Never on device.
- Device token: random, shown once, only its SHA-256 hash stored server-side,
  revocable per device, limited to heartbeat / poll / result.
- A device can only post results for jobs it claimed.
- HTTPS-ready: set `SYNC_OS_TLS_CERT` + `SYNC_OS_TLS_KEY` on the server for
  direct TLS, or use a TLS reverse proxy. Plain HTTP here is localhost only.

## Supabase SQL (proposal only — do not run on production)
`sql/001_sync_os_phase2.sql` and `COPY-PASTE-SQL.md`: `sync_devices`,
`lookup_jobs`, `lookup_results`, RLS enabled with no direct-access policies
(device never holds Supabase keys; CardFlow server mediates).
**Needs Dustin's approval + review + backup before anyone runs it.**

## Tests
```
python tests\test_phase1.py
python tests\test_phase2.py
```
Phase 2: auth rejected (no/bad/revoked token), device token cannot
submit/register, dedupe, poll→process→result roundtrip, other-device result
refused, revoke takes effect immediately.

## Rollback
Close both windows, delete the folder. Production CardFlow was never touched.

## Honest status
Pass (simulated): device registration/token/revoke, authenticated
submit/poll/result/heartbeat, dedupe, plain dashboard, Phase 1 queue intact.
Not done: production CardFlow integration (needs Dustin to approve a deploy
+ the SQL), real catalog/pricing sources (Phase 3/4), AI, 24–48h run.
