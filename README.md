# CardFlow Sync OS — V0.1.0 Alpha (Phase 1)

Standalone local app. **Simulated only.** Not connected to live CardFlow,
no production database, no scraping, no marketplace changes.

## Install (Windows)
1. Install Python 3.11+ from python.org (check "Add Python to PATH").
2. Unzip `CardFlow-Sync-OS-V0.1.0-Alpha.zip`.
3. Double-click `start-windows.bat` (or run `python sync_os.py`).
4. Open http://localhost:8765

No extra packages needed — Python standard library only.

## Use
- **Add simulated jobs** queues test lookups (one is a duplicate on purpose).
- Start / Pause / Resume / Stop controls processing.
- Retry failed re-queues failed jobs.
- Jobs, stats, errors and log show on the dashboard. Data saves in `sync_os.db`
  next to the app; interrupted jobs resume after a restart.

## Auto-start (optional, later)
Windows Task Scheduler → Create Task → At log on → start `start-windows.bat`.
Not enabled automatically in Phase 1.

## Rollback
Close the window, delete the folder. Nothing outside the folder is changed.

## Phase 1 acceptance (simulated)
Pass: local queue, dedupe, priority order, retry with backoff, pause/resume/stop,
crash recovery, unknown card returns "not found" (no invented price), dashboard stats/log.
Not tested (later phases): real CardFlow connection, real catalog/pricing sources,
AI verification, 24–48h run, marketplace sync.
