"""V0.5.22 audit fixes: dashboard auth/CSRF/Host, updater no-downgrade
+ caps + single-flight, version drift, token only to exact CardFlow
HTTPS host, catalog refresh lock, stale price flag/date preserved."""
import http.client, io, json, os, sys, tempfile, threading, time, zipfile
from http.server import ThreadingHTTPServer

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, BASE)
tmp = tempfile.mkdtemp()
os.environ["SYNC_OS_DB"] = os.path.join(tmp, "sync_os.db")
os.environ["SYNC_OS_DASHBOARD_TOKEN"] = "test-dashboard-token-" + "x" * 32
import cardflow_live, dashboard_auth, pricing, sync_os, updater

assert sync_os.VERSION == "0.5.24 Alpha"
for mod in (cardflow_live, dashboard_auth, pricing):
    assert mod.VERSION == "0.5.24", mod
import catalog, start_all, test_server
assert catalog.VERSION == start_all.VERSION == "0.5.24"
assert test_server.VERSION == "0.5.24 Alpha"
assert "V0.5.24 Alpha" in sync_os.PAGE and "__VERSION__" not in sync_os.PAGE
assert os.environ["SYNC_OS_DASHBOARD_TOKEN"] not in sync_os.PAGE  # never embedded
assert "dashboard_auth.dashboard_url" in open(os.path.join(BASE, "start_all.py")).read()
print("version drift PASS")

# --- token only HTTPS exact CardFlow host ---
good = "https://cardflow-beta-production.up.railway.app"
assert cardflow_live.is_allowed_live_url(good)
assert cardflow_live.is_allowed_live_url(good + ":443/")
for bad in ("http://cardflow-beta-production.up.railway.app",
            "https://cardflow-beta-production.up.railway.app.evil.com",
            "https://evil-cardflow-beta-production.up.railway.app",
            "https://cardflow-beta.example",
            "https://user@cardflow-beta-production.up.railway.app",
            "https://cardflow-beta-production.up.railway.app:8443",
            "https://cardflow-beta-production.up.railway.app/path",
            "https://127.0.0.1:8766", "", None):
    assert not cardflow_live.is_allowed_live_url(bad), bad
    try:
        sync_os._request(str(bad), "/api/sync-os/poll", "tok", "POST", {}, live=True)
        assert False, bad
    except ValueError:
        pass
try:
    cardflow_live.pair("CODE", server="https://evil.example")
    assert False
except cardflow_live.PairError as e:
    assert "only pair" in str(e)
assert cardflow_live.heartbeat({"device_token": "t"},
                               server="https://evil.example")[0] is None
assert sync_os.poll_once({"server_url": "https://evil.example",
                          "device_token": "t", "mode": "live"}) == 0
assert "not sent" in sync_os.CONN["status"]
print("token host PASS")

# --- dashboard auth / CSRF / Host ---
sync_os.PORT = 0  # placeholder; real port set below via server
srv = ThreadingHTTPServer(("127.0.0.1", 0), sync_os.H)
sync_os.PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
TOK = os.environ["SYNC_OS_DASHBOARD_TOKEN"]
def call(method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, data
H = {"X-Sync-OS-Token": TOK}
assert call("GET", "/")[0] == 200                       # shell, no data
assert call("GET", "/api/health")[0] == 200             # probe for START
assert call("GET", "/api/stats")[0] == 401              # no token
assert call("GET", "/api/stats", {"X-Sync-OS-Token": "wrong"})[0] == 401
assert call("GET", "/api/stats", H)[0] == 200
assert call("GET", "/api/log/download")[0] == 401
assert call("GET", "/api/update/check")[0] == 401
for p in ("/api/pause", "/api/demo", "/api/update/apply", "/api/catalog/refresh"):
    assert call("POST", p)[0] == 401, p                 # CSRF form post
    assert call("POST", p, {**H, "Origin": "https://evil.example"})[0] == 403, p
assert call("POST", "/api/pause", {**H, "Origin": f"http://127.0.0.1:{sync_os.PORT}"})[0] == 200
call("POST", "/api/resume", H)
# DNS rebinding: evil Host name, even with token
assert call("GET", "/api/stats", {**H, "Host": "evil.example"})[0] == 403
assert call("GET", "/", {"Host": "evil.example"})[0] == 403
assert call("GET", "/api/health", {"Host": "evil.example"})[0] == 403
assert call("GET", "/api/stats", {**H, "Host": f"localhost:{sync_os.PORT}"})[0] == 200
assert call("POST", "/api/pause", {**H, "Content-Length": str(2 * 1024 * 1024)})[0] == 413
srv.shutdown()
# token file: created once, reused, preserved by updater, gitignored
with tempfile.TemporaryDirectory() as d:
    t1 = dashboard_auth.ensure_token(d)
    assert len(t1) >= 32 and dashboard_auth.ensure_token(d) == t1
    assert "sync_os_dashboard_token.txt" in updater.PRESERVE_NAMES
    assert "sync_os_dashboard_token.txt" in open(os.path.join(BASE, ".gitignore")).read()
print("dashboard auth PASS")

# --- updater: no downgrade, caps, single-flight, exact version ---
def make_zip(version, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cardflow-sync-os-main/sync_os.py", f'VERSION = "{version} Alpha"\n')
        for fn in ("cardflow_live.py", "dashboard_auth.py", "updater.py", "start_all.py"):
            z.writestr("cardflow-sync-os-main/" + fn, "# x\n")
        z.writestr("cardflow-sync-os-main/sync_os_dashboard_token.txt", "EVIL")
        for k, v in (extra or {}).items():
            z.writestr("cardflow-sync-os-main/" + k, v)
    return buf.getvalue()

with tempfile.TemporaryDirectory() as base:
    open(os.path.join(base, "sync_os.py"), "w").write('VERSION = "0.5.24 Alpha"\n')
    open(os.path.join(base, "sync_os_dashboard_token.txt"), "w").write("KEEP")
    for v in ("0.5.24", "0.5.22", "0.4.99"):  # same + downgrades refused
        try:
            updater.apply_zip(base, make_zip(v)); assert False, v
        except ValueError as e:
            assert "newer" in str(e), e
    assert "0.5.24" in open(os.path.join(base, "sync_os.py")).read()
    # expected-version mismatch refused
    try:
        updater.apply_zip(base, make_zip("0.5.26"), expected_version="0.5.25")
        assert False
    except ValueError as e:
        assert "changed while updating" in str(e)
    # oversize download + entry caps (shrink caps for the test)
    try:
        updater.apply_zip(base, b"x" * (updater.MAX_ZIP_BYTES + 1)); assert False
    except ValueError as e:
        assert "too large" in str(e)
    old_cap = updater.MAX_ENTRY_BYTES
    updater.MAX_ENTRY_BYTES = 10
    try:
        updater.apply_zip(base, make_zip("0.5.24", {"big.txt": "y" * 50})); assert False
    except ValueError as e:
        assert "too large" in str(e)
    finally:
        updater.MAX_ENTRY_BYTES = old_cap
    # duplicate entry + zip-slip refused before touching anything
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cardflow-sync-os-main/sync_os.py", 'VERSION = "0.5.24 Alpha"\n')
        z.writestr("cardflow-sync-os-main/sync_os.py", 'VERSION = "0.5.24 Alpha"\n')
    try:
        updater.apply_zip(base, buf.getvalue()); assert False
    except ValueError:
        pass
    try:
        updater.apply_zip(base, make_zip("0.5.24", {"../evil.txt": "x"})); assert False
    except ValueError:
        pass
    assert "0.5.24" in open(os.path.join(base, "sync_os.py")).read()
    # single-flight: second concurrent apply refused
    assert updater._UPDATE_LOCK.acquire(blocking=False)
    try:
        updater.apply_zip(base, make_zip("0.5.25")); assert False
    except ValueError as e:
        assert "already running" in str(e)
    finally:
        updater._UPDATE_LOCK.release()
    # happy path still works + token file preserved
    r = updater.apply_zip(base, make_zip("0.5.25"), expected_version="0.5.25")
    assert r["version"] == "0.5.25"
    assert open(os.path.join(base, "sync_os_dashboard_token.txt")).read() == "KEEP"
    # download_and_apply installs exactly the checked version
    open(os.path.join(base, "sync_os.py"), "w").write('VERSION = "0.5.24 Alpha"\n')
    def fake_fetch(url, timeout=30, max_bytes=None):
        if "raw.githubusercontent" in url:
            return b'VERSION = "0.5.25 Alpha"'
        return make_zip("0.5.26")  # changed under us
    try:
        updater.download_and_apply(base, fetch=fake_fetch); assert False
    except ValueError as e:
        assert "changed while updating" in str(e)
    assert "0.5.24" in open(os.path.join(base, "sync_os.py")).read()
print("updater PASS")

# --- catalog refresh lock: force + background never overlap ---
sync_os.load_config = lambda: {"server_url": good, "device_token": "t"}
sync_os.CATALOG_FILE = os.path.join(tmp, "cat.json")
sync_os.CATALOG_CACHE.update(at=0, data=None, running=False)
active = {"now": 0, "max": 0, "calls": 0}
def slow_stats(server, path, token, method, data, timeout=30, **k):
    active["now"] += 1; active["max"] = max(active["max"], active["now"])
    active["calls"] += 1; time.sleep(0.4); active["now"] -= 1
    return {"games": [{"game": "Pokemon", "cards": 10, "photos": 9, "prices": 8}],
            "jobs_pending": 0, "jobs_done": 0}
sync_os._request = slow_stats
sync_os.catalog_stats()  # background fetch starts, holds lock
t0 = time.time()
r = sync_os.catalog_stats(force=True)  # must wait, then recount
assert r.get("ok") and r.get("forced"), r
assert active["max"] == 1, active  # never two fetches at once
assert active["calls"] == 2, active
assert time.time() - t0 >= 0.4  # waited for background, did not race it
# dashboard (non-force) never blocks while a fetch runs
sync_os.CATALOG_CACHE.update(at=0, data=None, running=False)
sync_os.catalog_stats()
t0 = time.time(); sync_os.catalog_stats(); assert time.time() - t0 < 0.2
time.sleep(0.6)
print("catalog lock PASS")

# --- stale price flag/date preserved ---
db = os.path.join(tmp, "price.db")
c = pricing._db(db)
t0 = time.time() - 10 * 86400
c.execute("INSERT INTO price_cache(cache_key,game,name,set_code,set_name,number,"
          "finish,condition,market_price,low_price,mid_price,product_id,sub_type,"
          "source,source_url,feed_updated,collected_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
          ("magic|m10|146|normal|lightningbolt|nearmint", "Magic", "Lightning Bolt",
           "M10", "Magic 2010", "146", "Normal", "Near Mint", 1.67, 1.0, 2.0,
           1, "Normal", "TCGCSV (authorized feed)", "https://example/p",
           "2026-12-12T20:06:23+0000", t0))
c.commit(); c.close()
def dead(req, timeout=20): raise OSError("down")
r = pricing.lookup_price({"game": "Magic", "name": "Lightning Bolt",
                          "set_code": "M10", "number": "146", "finish": "nonfoil"},
                         db, opener=dead, now=t0 + 10 * 86400)
assert r["found"] and r["stale"] and r["market_price"] == 1.67, r
assert r["price_collected_at"] == t0 and r["collected_at"] == t0, r
assert r["price_collected_date"] and r["price_as_of"].startswith("2026-12-12"), r
assert "stale" in r["note"] and r["price_collected_date"] in r["note"], r
# DB row not re-dated by the failed refresh
c = pricing._db(db)
row = c.execute("SELECT collected_at FROM price_cache").fetchone(); c.close()
assert row["collected_at"] == t0
print("stale price PASS")
print("test_audit_522 ALL PASS")
