# Release Notes — V0.1.0 Alpha (Phase 1)
- Standalone Python app, stdlib only, SQLite local job queue.
- Local dashboard (CardFlow blue/lime): start/pause/resume/stop, retry failed,
  simulated connection status, job counts, log, uptime, RAM, AI usage $0.
- Simulated lookup jobs: priority, dedupe, retry + exponential backoff, crash recovery.
- Known limitations: simulated catalog (3 test cards); no live CardFlow connection,
  no real pricing/catalog/image sources, no AI, no auto-start installer, no updates check.
- Rollback: delete folder; no production system touched.
- Next: Phase 2 secure test connection — only after Dustin approves Phase 1 results.
