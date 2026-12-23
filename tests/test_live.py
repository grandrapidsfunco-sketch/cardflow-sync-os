"""V0.5.1 live CardFlow tests: pairing prompt, friendly errors, live
heartbeat/poll/result contract, TCGCSV-primary identity+price, top-ten
games scope with terms-gated stubs. Mock server only - no live network
except recorded TCGCSV fixture."""
import json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, BASE)
tmp = tempfile.mkdtemp()
os.environ["SYNC_OS_DB"] = os.path.join(tmp, "sync_os.db")
os.environ["SYNC_OS_LIVE_CONFIG"] = os.path.join(tmp, "sync_os_live_config.json")
import cardflow_live, pricing, start_all, sync_os
cardflow_live.ALLOWED_LIVE_HOSTS.add("127.0.0.1")  # mock server only
sync_os.DB_PATH = os.environ["SYNC_OS_DB"]

# --- mock live CardFlow (contract from cardflow-beta V0.12.386) ---
STATE = {"jobs": [], "results": [], "heartbeats": 0, "polls": 0,
         "pair_bodies": []}

class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/sync-os/pair":
            STATE["pair_bodies"].append(body)
            if body.get("code") == "TABLES":
                return self._json({"error": "sync tables missing"}, 503)
            if body.get("code") != "GOOD-CODE":
                return self._json({"error": "invalid or expired code"}, 401)
            return self._json({"device_id": "dev-1", "token": "tok-live-1",
                               "owner": "Dustin"})
        if self.headers.get("Authorization") != "Bearer tok-live-1":
            return self._json({"error": "unauthorized"}, 401)
        if self.path == "/api/sync-os/heartbeat":
            STATE["heartbeats"] += 1
            return self._json({"ok": True})
        if self.path == "/api/sync-os/poll":
            STATE["polls"] += 1
            job = STATE["jobs"].pop(0) if STATE["jobs"] else None
            return self._json({"job": job})
        if self.path == "/api/sync-os/result":
            STATE["results"].append(body)
            return self._json({"ok": True})
        return self._json({"error": "not found"}, 404)

server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_address[1]}"
CFG_PATH = os.path.join(tmp, "live.json")

# 1. Friendly errors: wrong/expired code, 503 tables, unreachable
for status, needle in ((401, "fresh Sync OS pairing code"),
                       (410, "expired"), (503, "tables are not set up"),
                       (None, "Could not reach live CardFlow")):
    msg = cardflow_live.friendly_error(status, {}, action="pair")
    assert needle in msg, (status, msg)
try:
    cardflow_live.pair("TABLES", server=URL); assert False
except cardflow_live.PairError as e:
    assert e.status == 503 and "not set up" in str(e) and not e.retryable

# 2. One-click pairing prompt: wrong code retries, good code pairs + saves
answers = iter(["WRONG", "GOOD-CODE"])
cfg = start_all.ensure_live_paired(
    "Dustin-PC", input_fn=lambda prompt="": next(answers),
    server_url=URL, config_path=CFG_PATH)
assert cfg["mode"] == "live" and cfg["device_token"] == "tok-live-1"
assert cfg["owner"] == "Dustin" and cfg["server_url"] == URL
saved = json.load(open(CFG_PATH))
assert saved["device_token"] == "tok-live-1"
assert STATE["pair_bodies"][-1] == {"code": "GOOD-CODE", "name": "Dustin-PC"}

# 3. Second run: saved pairing reused, NO prompt
def no_prompt(prompt=""):
    raise AssertionError("must not prompt when already paired")
cfg2 = start_all.ensure_live_paired("Dustin-PC", input_fn=no_prompt,
                                    server_url=URL, config_path=CFG_PATH)
assert cfg2["device_id"] == "dev-1"

# 4. Blank code cancels plainly, saves nothing
blank_path = os.path.join(tmp, "blank.json")
try:
    start_all.ensure_live_paired(input_fn=lambda prompt="": "  ",
                                 server_url=URL, config_path=blank_path)
    assert False
except start_all.StartError as e:
    assert "cancelled" in str(e) and not os.path.exists(blank_path)

# 5. Live poll: null job, then a real job -> result POST {job_id, result},
#    simulated demo data never allowed live
seen = {}
real_lookup = sync_os.lookup
def fake_lookup(payload, allow_simulated=True):
    seen["allow_simulated"] = allow_simulated
    return {"found": True, "simulated": False, "name": payload["name"],
            "source": "TCGCSV (authorized feed)", "market_price": 1.67}
sync_os.lookup = fake_lookup
try:
    assert sync_os.poll_once(cfg) == 0  # job: null
    STATE["jobs"] = [{"id": "job-9", "payload": {
        "game": "Magic", "name": "Lightning Bolt", "set": "Magic 2010",
        "set_code": "M10", "number": "146", "finish": "nonfoil",
        "condition": "Near Mint", "requested": ["identity", "price"]}}]
    assert sync_os.poll_once(cfg) == 1
finally:
    sync_os.lookup = real_lookup
assert seen["allow_simulated"] is False
assert STATE["heartbeats"] >= 2 and STATE["polls"] >= 2
res = STATE["results"][-1]["results"][-1]  # V0.5.7 bulk
assert res["job_id"] == "job-9" and res["result"]["found"]
assert res["result"]["requested"] == ["identity", "price"]
assert sync_os.CONN["status"] == "Connected to live CardFlow"
assert sync_os.CONN["mode"] == "live"

# 6. TCGCSV PRIMARY identity+price (recorded fixture, no network)
FIX = json.load(open(os.path.join(os.path.dirname(__file__),
                                  "fixtures", "tcgcsv_m10.json")))
class Resp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass
def opener(req, timeout=20):
    url = req.full_url
    if url.endswith("last-updated.txt"):
        return Resp(b"2026-12-21T20:06:23+0000")
    for kind in ("groups", "products", "prices"):
        if url.endswith("/" + kind):
            return Resp(json.dumps(FIX[kind]).encode())
    raise AssertionError(url)
BOLT = {"game": "Magic", "name": "Lightning Bolt", "set_code": "M10",
        "number": "146", "finish": "nonfoil", "condition": "Near Mint"}
db = os.path.join(tmp, "identity.db")
ident = pricing.lookup_identity(BOLT, db, opener=opener)
assert ident["found"] and ident["name"] == "Lightning Bolt", ident
assert ident["set"].startswith("Magic 2010") and ident["finish"] == "Normal"
assert ident["source"] == "TCGCSV (authorized feed)" and ident["product_id"]
# identity ignores condition (price does not); unknown game manual, no guess
assert pricing.CATEGORIES["lorcana"] == 71
assert pricing.lookup_identity({**BOLT, "condition": "Damaged"}, db,
                               opener=opener)["found"]
assert not pricing.lookup_identity({**BOLT, "game": "Riftbound"}, db,
                                   opener=opener)["found"]

# 7. Engine priority: TCGCSV primary wins, Scryfall gap-fill
from research import default_modules, default_engine
mods = default_modules(db, opener=opener)
assert mods[0].name == "TCGCSV (authorized feed)" and mods[0].priority == 10
assert mods[1].name == "Scryfall API" and mods[1].priority > mods[0].priority
out = default_engine(os.path.join(tmp, "engine.db"), opener=opener).research(BOLT)
assert out["found"] and out["source"] == "TCGCSV (authorized feed)", out

# 8. Top-ten scope, terms-gated stubs fetch nothing
games = [g["game"] for g in cardflow_live.GAMES]
assert games == ["Pokemon", "Magic", "Yu-Gi-Oh", "One Piece", "Lorcana",
                 "Digimon", "Weiss Schwarz", "Flesh and Blood",
                 "Star Wars Unlimited", "Dragon Ball"], games
by_name = {m.name: m for m in mods}
for name in ("TCGdex", "YGOPRODeck", "One Piece catalog (source TBD)",
             "Lorcana catalog (source TBD)",
             "Digimon catalog gap-fill (source TBD)",
             "Weiss Schwarz catalog gap-fill (source TBD)",
             "Flesh and Blood catalog gap-fill (source TBD)",
             "Star Wars Unlimited catalog gap-fill (source TBD)",
             "Dragon Ball catalog gap-fill (source TBD)"):
    assert by_name[name].status == "terms-check-required", name
for g in games:
    assert g in sync_os.PAGE, g
assert "top ten" in sync_os.PAGE
assert "All ten games use the same rules" in sync_os.PAGE
assert "not wired" not in sync_os.PAGE
assert "Yu-Gi-Oh searches by card number first" in sync_os.PAGE
st = sync_os.stats()
assert [g["game"] for g in st["games"]] == games
assert len(st["pipeline"]) == 3 and "Yu-Gi-Oh number-first" in st["pipeline_note"]
# Yu-Gi-Oh number-first is order-only: same exact verification as Magic
prods = [{"name": "Dark Magician", "extendedData": [{"name": "Number", "value": "CT13-EN003"}]},
         {"name": "Dark Magician", "extendedData": [{"name": "Number", "value": "LOB-005"}]}]
assert len(pricing._exact_products(prods, "Dark Magician", "CT13-EN003", "yu-gi-oh")) == 1
assert len(pricing._exact_products(prods, "Dark Magician", "CT13-EN003", "magic")) == 1
assert pricing._exact_products(prods, "Wrong Name", "CT13-EN003", "yu-gi-oh") == []
assert sync_os.VERSION == "0.5.23 Alpha"

# 9. Live config gitignored; test mode still available
gi = open(os.path.join(BASE, ".gitignore")).read()
assert "sync_os_live_config.json" in gi and "sync_os_config.json" in gi
assert os.path.exists(os.path.join(BASE, "START-TEST-MODE.bat"))

server.shutdown()
print("ALL LIVE TESTS PASS")
