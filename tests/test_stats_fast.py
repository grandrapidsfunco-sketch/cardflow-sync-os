"""Catalog stats must never block the dashboard (2026-12-22 timeout)."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SYNC_OS_DB", "/tmp/sync-os-stats-test.db")
import sync_os
sync_os.CATALOG_FILE="/tmp/sync-os-catalog-cache-test.json"
try: os.remove(sync_os.CATALOG_FILE)
except Exception: pass

assert sync_os.VERSION == "0.5.23 Alpha"
sync_os.load_config = lambda: {"server_url": "https://cardflow-beta-production.up.railway.app",
                               "device_token": "test-token"}
calls = []
def slow_request(server, path, token, method, body, timeout=30, **k):
    calls.append(path); time.sleep(2)
    return {"games": [{"game": "Pokemon", "cards": 1}], "overall": {"cards": 1}}
sync_os._request = slow_request
sync_os.CATALOG_CACHE.update(at=0, data=None, running=False)
t = time.time(); r = sync_os.catalog_stats()
assert time.time() - t < 0.5 and r.get("computing"), r
t = time.time(); r = sync_os.catalog_stats()
assert time.time() - t < 0.5, "second call blocked"
time.sleep(2.3)
r = sync_os.catalog_stats()
assert r["games"][0]["game"] == "Pokemon", r
assert len(calls) == 1, calls
# Slow CardFlow after good data: keep last good, plain note only if none.
sync_os._request = lambda *a, **k: (_ for _ in ()).throw(TimeoutError("timed out"))
sync_os.CATALOG_CACHE["at"] = 0
r = sync_os.catalog_stats(); assert r["games"], r
time.sleep(0.3)
r = sync_os.catalog_stats(); assert r["games"], "last good totals lost"
sync_os.CATALOG_CACHE.update(at=0, data=None, running=False)
try: os.remove(sync_os.CATALOG_FILE)
except Exception: pass
r = sync_os.catalog_stats(); assert r.get("computing")
time.sleep(0.3)
r = sync_os.catalog_stats()
assert "slow to answer" in r["message"] and "timed out" not in r["message"], r
print("ALL PASS stats-fast")

# V0.5.12: never blank/downgrade; last good persists to disk.
good = {"games": [{"game": "Magic", "cards": 107844, "photos": 104900, "prices": 104167},
                  {"game": "Pokemon", "cards": 28848, "photos": 28531, "prices": 28424}],
        "overall": {"cards": 136692}, "jobs_pending": 5, "jobs_done": 9}
blank = {"games": [{"game": "Magic", "cards": None, "photos": None, "prices": None},
                   {"game": "Pokemon", "cards": 0, "photos": 0, "prices": 0}],
         "overall": {"cards": None}, "jobs_pending": None, "jobs_done": None}
m = sync_os._merge_catalog(good, blank)
assert m["overall"]["cards"] == 136692 and m["games"][0]["cards"] == 107844 and m["jobs_done"] == 9, m
assert sync_os._merge_catalog(good, {"computing": True}) is good
sync_os.CATALOG_FILE = "/tmp/sync-os-catalog-cache-test.json"
sync_os._save_catalog(good)
assert sync_os._load_catalog()["overall"]["cards"] == 136692
sync_os.CATALOG_CACHE.update(at=0, data=None, running=False)
sync_os._request = lambda *a, **k: (_ for _ in ()).throw(TimeoutError("timed out"))
r = sync_os.catalog_stats()
assert r["games"][0]["cards"] == 107844, ("restart must serve saved last good", r)
assert "querySelector('table')" in sync_os.PAGE, "JS must not blank rendered table"
print("ALL PASS stats-never-blank")
