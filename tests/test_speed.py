"""V0.5.9 speed: claim 100, 16 parallel, parallel lookup, one bulk result request."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["SYNC_OS_DB"] = tempfile.mktemp(suffix=".db")
import sync_os

calls = []
def fake_request(server, path, token, method="GET", data=None, timeout=30, **k):
    calls.append((path, data))
    if path.endswith("/poll"):
        assert data == {"limit": 100, "cards": 2000}, data
        return {"jobs": [{"id": f"job-{i}", "priority": 3,
                          "payload": {"game": "Magic", "name": f"Card {i}"}}
                         for i in range(100)]}
    return {"ok": True}

def slow_lookup(payload, allow_simulated=True):
    time.sleep(0.3)  # one card's lookup work
    return {"found": True, "name": payload["name"]}

sync_os._request = fake_request
sync_os.lookup = slow_lookup
t0 = time.time()
handled = sync_os._poll_live({"device_name": "Dustin-PC"}, "http://x", "tok")
elapsed = time.time() - t0
assert handled == 100, handled
results = [c for c in calls if c[0].endswith("/result")]
assert len(results) == 1 and len(results[0][1]["results"]) == 100, results
seq = 100 * 0.3
print(f"100 jobs in {elapsed:.2f}s = {100/elapsed:.1f} jobs/sec "
      f"(sequential would be ~{seq:.1f}s = {100/seq:.1f} jobs/sec)")
assert elapsed < seq / 3, elapsed
print("ALL PASS")
