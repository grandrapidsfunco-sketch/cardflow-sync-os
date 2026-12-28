# CardFlow Sync OS — V0.5.26 Alpha (live CardFlow)

**Live connection:** Sync OS pairs once with live CardFlow
(`https://cardflow-beta-production.up.railway.app/api/sync-os/*`, server
contract cardflow-beta V0.12.386) using a pairing code from CardFlow
More/Admin settings, then polls for research jobs and posts results back.
**TCG (TCGCSV feed) is primary for identity + price for every game, same
as current CardFlow.** Scryfall and all other sources are gap-fill only,
enabled only after their terms checks (see `SOURCE-REGISTRY.md`).

**Games — top ten, identical pipeline for all** (scan fields, data,
pricing rules; Magic is not checked differently than Yu-Gi-Oh):
Pokemon, Magic, Yu-Gi-Oh, One Piece, Lorcana, Digimon, Weiss Schwarz,
Flesh and Blood, Star Wars Unlimited, Dragon Ball.
Pipeline: 1) TCGCSV primary identity+price (exact name/set/number/finish),
2) that game's gap-fill source only if TCGCSV cannot verify (terms-gated
stubs fetch nothing), 3) manual review — nothing invented, no substitute
printing/finish/condition, no simulated data ever sent live.
**Only exception: Yu-Gi-Oh search priority is exact printed number first,
then title** (number identifies the reprint).
TCGCSV is wired and enabled for **all ten games** (category IDs verified
live from the feed 2026-12-22: Pokemon 3, Magic 1, Yu-Gi-Oh 2, One Piece
68, Lorcana 71, Digimon 63, Weiss Schwarz 20, Flesh and Blood 62, Star
Wars Unlimited 79, Dragon Ball 80 = Fusion World; Dragon Ball Masters 27
only when named explicitly). Same catalog + pricing rules for every game.

Sync OS fills the **cloud catalog** with catalog-gap research.
Submitted and saved cards identify, price, and refresh from that
cloud catalog in CardFlow; they are not sent back to this computer.
Catalog prices refresh every **48 hours by default**
(24h/48h/72h/7d/manual); unavailable refresh keeps the last known
price with its **age shown**; a refreshed market price **never
auto-changes a live listing price**. Market price is Near Mint only (no
condition split in the feed; other conditions flag manual review).
eBay lowest Buy It Now + shipping flags manual review (no approved eBay
Browse API access; never scraped). Image references are original URL
references only, never downloaded.

## Start it (Windows) — one double-click, code typed once
1. Download the ZIP (GitHub green **Code** → **Download ZIP**) and unzip it.
   If Windows asks, choose **Replace the files in the destination**.
2. **Close any old black/minimized Sync OS windows** from earlier versions.
3. Double-click **`START-CARDFLOW-SYNC-OS.bat`**.
4. First time only: open CardFlow → **More/Admin settings**, find the
   **Sync OS pairing code**, type it in the black window, press Enter.
   Wrong/expired code? It says so plainly and lets you type a fresh one.
   If it says the Sync OS tables are not set up yet (503), the server side
   is not ready — wait for Steve, then double-click START again; no code
   is used up.
5. Dashboard opens (START opens it with its private link so other
   websites cannot control Sync OS; the browser remembers it, and
   Update now reopens it by itself after restarting) and should say
   **Connected to live CardFlow**. Sync OS keeps polling in the background.

Later runs need **no typing** — the pairing is saved in
`sync_os_live_config.json` on this computer (gitignored; never share or
commit it). No admin keys, ever. Python must be installed once
(python.org, check **"Add python.exe to PATH"**). Nothing else to install.

## Isolated test mode (never touches live CardFlow)
Double-click **`START-TEST-MODE.bat`** (or `python start_all.py --test`,
or `SYNC_OS_MODE=test`): the old local test server + simulated demo jobs.
Close live Sync OS windows first — it refuses to mix modes and says so.
`submit-test-job.bat` sends a test job in test mode only.

## Security shape
- Pairing code is one-time, shown in CardFlow More/Admin, typed once here.
- Device token: random, saved only in the gitignored local config,
  sent as `Authorization: Bearer …` ONLY to the exact CardFlow HTTPS
  host (cardflow-beta-production.up.railway.app; any other configured
  address is refused before sending, redirects refused), limited to
  heartbeat / poll / result, revocable server-side per device.
- Dashboard (127.0.0.1 only): every API call needs the random token in
  `sync_os_dashboard_token.txt` (gitignored, kept across updates).
  START and the Update-now restart open the page with the token in
  the URL `#fragment` (never sent to a server, stripped from the
  address bar) and the browser remembers it, so an update never
  strands the open tab on a token prompt; Host/Origin are checked
  too, so visited websites cannot pause/update Sync OS. If a tab
  ever asks for the private link, press the Windows key, type
  `START-CARDFLOW-SYNC-OS.bat`, and click the result - Update now
  does not remove that file.
- Updates: ZIP must be a strictly newer version than installed (no
  downgrade), match the checked version, and pass size/path caps;
  one update at a time.
- Live results never contain simulated demo data.

## Tests
```
python tests\test_phase1.py
python tests\test_phase2.py
python tests\test_start_all.py
python tests\test_phase3.py
python tests\test_research.py
python tests\test_phase4.py
python tests\test_images_pricing_refresh.py
python tests\test_live.py
python tests\test_top_ten.py
```

## Rollback
Close the minimized background windows, delete the folder (and remove the
device in CardFlow if paired). Live CardFlow data is only the jobs/results
Sync OS was asked to research.

## Honest status
**Real:** live pairing/poll/result client (mock-server tested against the
V0.12.386 contract; live pairing itself needs Dustin's code + server tables
ready), TCGCSV primary identity+price (exact printing/finish, Near Mint
basis, 48h refresh, stale flagged), Scryfall Magic gap-fill, image URL
references, plain dashboard with top-ten games/settings.
**Not yet:** gap-fill sources beyond Scryfall (TCGdex/YGOPRODeck/etc. are
disabled stubs pending terms checks), eBay Browse API access, AI
verification, 24–48h run.
