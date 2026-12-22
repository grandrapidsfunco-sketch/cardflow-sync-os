# CardFlow Sync OS — V0.4.1 Alpha (Phase 4)

**This is a research engine, not a scraper for any one website.** CardFlow
sends a card research request (game, name, set, collector number, finish,
condition); Sync OS checks its own catalog first, then asks interchangeable
**source modules** in priority order, compares what they say, verifies the
exact printing, and saves the answer with its source, date, and permitted
use. If no permitted source can verify it, the job is flagged for manual
review — nothing invented, no CAPTCHA/auth/rate-limit bypass, ever.

Sources today: **Scryfall (Magic catalog) is live** and **TCGCSV pricing
is live** — Lightning Bolt M10 #146 shows its real TCGplayer market price
from the TCGCSV daily feed. Prices refresh every **48 hours by default**
(configurable 24h/48h/72h/7d/manual), distributed over time with
owned/listed cards first and bulk set files; if a refresh is unavailable
the last known price is kept with its **age shown**, and a refreshed
market price **never auto-changes a live listing price**. Every catalog
record attempts a verified **original image URL reference** (separate
from the product-page URL; exact card/set/number/language/artwork;
broken-link check + recovery; reference-only unless rights permit
display). TCGplayer permitted-data research: `TCGPLAYER-RESEARCH.md`.
Price rules: exact printing + finish only; Near Mint only (the feed's
market price has no condition split, so other conditions flag manual
review — never substituted). eBay lowest Buy It Now + shipping flags
manual review (no approved eBay Browse API access configured; never
scraped). Registered but **not enabled yet** (terms check first, see
`SOURCE-REGISTRY.md`): TCGdex (Pokémon), YGOPRODeck (Yu-Gi-Oh), web
search via supported tools only. Pokémon/Yu-Gi-Oh catalog demo jobs are
still simulated and labeled that way. Still **not connected to live
CardFlow** — jobs come from the isolated test queue. No production
database writes.

## Start it (Windows) — one double-click, no keys to type
1. Download the ZIP (GitHub green **Code** → **Download ZIP**) and unzip it.
   If Windows asks, choose **Replace the files in the destination**.
2. **Close any old black windows** from earlier tries.
3. Double-click **`START-CARDFLOW-SYNC-OS.bat`**. That's the only file.

It does everything itself: makes a private local test key file
(`local_test_key.txt`, never share it, never put it on GitHub), starts the
test server in the background, registers this computer, starts Sync OS, and
opens the dashboard at http://localhost:8765. No admin key to invent,
remember, or type — that step is gone.

Running it again is safe: it reuses what's already running and registered.
If an old test server window is still open from the earlier setup, it says
so in plain words — close the old black windows and double-click again.

Send a test job: double-click **`submit-test-job.bat`** (no key to type).
It sends a real Magic job — Lightning Bolt, Magic 2010 (M10) #146 — and
within a few seconds the dashboard shows it found via Scryfall. Send it
again and it answers from the local catalog instantly, no new lookup.
**Add simulated jobs** on the dashboard still works too (its Magic job is
real now; the Pokémon ones are simulated).

Python must be installed once (python.org, check **"Add python.exe to
PATH"**). Nothing else to install.

## Security shape (same as planned production)
- The local test key only guards the isolated test server on this computer.
  Production will not use a key file like this.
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
python tests\test_start_all.py
python tests\test_phase3.py
python tests\test_research.py
python tests\test_phase4.py
```
One-click start: key file generated/reused, full start with zero input,
second run reuses everything, test job roundtrip, rejected token
re-registers automatically, stale old server reported in plain words.

## Rollback
Close the minimized background windows, delete the folder. Production
CardFlow was never touched.

## Honest status
Pass: one-click start, device registration/token/revoke, dedupe, plain
dashboard, Phase 1 queue intact. **Real:** general research framework (`research/` — source plugin
interface, registry, orchestrator: cache-first, priority order, candidate
comparison, exact-printing verification, conflicts flagged, source/date/
permissions saved, manual-review queue) with Scryfall as first enabled
module (exact printing live-verified, foil/non-foil separate, cache reuse).
**Pricing (Phase 4):** TCGCSV authorized daily feed — exact
printing/finish market price, Near Mint only with basis stated, 7-day
reuse, stale flagged, source/feed date saved; eBay price manual review
(no approved Browse API access, never scraped). TCGdex/YGOPRODeck/
web-search modules are registered stubs, disabled pending terms checks.
Terms/rate limits in `SOURCE-REGISTRY.md`; images are URL references
only, never downloaded.
Not done: production CardFlow integration (needs Dustin to approve a deploy
+ the SQL), eBay Browse API access, enabling the stub sources (terms
check each), AI verification, 24–48h run.
