import json, os, sys, tempfile, threading, urllib.request, urllib.error
tmp = tempfile.mkdtemp()
os.environ["SYNC_OS_DB"] = os.path.join(tmp, "client.db")
os.environ["SYNC_OS_CONFIG"] = os.path.join(tmp, "no-config.json")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import test_server, sync_os

ADMIN = "test-admin-key-not-real"
server = test_server.make_server(0, db_path=os.path.join(tmp, "server.db"), admin_key=ADMIN)
port = server.server_address[1]
BASE = f"http://127.0.0.1:{port}"
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(path, method="GET", data=None, admin=None, token=None):
    req = urllib.request.Request(BASE + path, method=method)
    if admin: req.add_header("X-Admin-Key", admin)
    if token: req.add_header("Authorization", "Bearer " + token)
    body = None
    if data is not None:
        body = json.dumps(data).encode(); req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=body, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# health open, everything else locked
code, _ = call("/api/health"); assert code == 200
code, _ = call("/api/devices/register", "POST", {"name": "x"}); assert code == 401, "register needs admin"
code, _ = call("/api/devices/register", "POST", {"name": "x"}, admin="wrong"); assert code == 401
code, _ = call("/api/jobs/poll"); assert code == 401, "poll needs device token"
code, _ = call("/api/jobs/poll", token="bogus"); assert code == 401, "bad token rejected"
code, _ = call("/api/heartbeat", "POST", {}, token="bogus"); assert code == 401
code, _ = call("/api/stats"); assert code == 401, "stats needs admin"

# register device (token once, hash only stored)
code, dev = call("/api/devices/register", "POST", {"name": "Dustin-PC"}, admin=ADMIN)
assert code == 201 and dev["device_token"] and dev["device_id"], dev
token = dev["device_token"]
row = server.queue._db().execute("SELECT token_hash FROM sync_devices WHERE id=?",
                                 (dev["device_id"],)).fetchone()
assert token not in row["token_hash"] and len(row["token_hash"]) == 64, "hash only"

# device token is limited: cannot submit jobs or register devices
code, _ = call("/api/jobs", "POST", {"payload": {"name": "x"}}, token=token); assert code == 401
code, _ = call("/api/devices/register", "POST", {"name": "y"}, token=token); assert code == 401

# heartbeat + submit + dedupe
code, _ = call("/api/heartbeat", "POST", {}, token=token); assert code == 200
payload = {"game": "Pokemon", "name": "Pikachu", "number": "049/198"}
code, j1 = call("/api/jobs", "POST", {"payload": payload, "priority": 1}, admin=ADMIN)
assert code == 201 and not j1["duplicate"], j1
code, j2 = call("/api/jobs", "POST", {"payload": payload, "priority": 1}, admin=ADMIN)
assert j2["duplicate"] and j2["id"] == j1["id"], "server dedupe"
call("/api/jobs", "POST", {"payload": {"game": "Pokemon", "name": "Nope", "number": "999"}}, admin=ADMIN)

# client roundtrip: poll -> process -> result back on server
cfg = {"server_url": BASE, "device_token": token,
       "device_id": dev["device_id"], "device_name": "Dustin-PC"}
handled = sync_os.poll_once(cfg)
assert handled == 2, handled
code, st = call("/api/stats", admin=ADMIN)
assert st["counts"].get("done") == 2 and st["results"] == 2, st
assert sync_os.CONN["last_sync"] and "Connected" in sync_os.CONN["status"]
# second poll: nothing left, no duplicates created locally
assert sync_os.poll_once(cfg) == 0

# result for a job claimed by another device is refused
code, dev2 = call("/api/devices/register", "POST", {"name": "Other-PC"}, admin=ADMIN)
call("/api/jobs", "POST", {"payload": {"game": "Magic", "name": "Lightning Bolt", "number": "146"}}, admin=ADMIN)
code, got = call("/api/jobs/poll", token=token); job_id = got["jobs"][0]["id"]
code, _ = call(f"/api/jobs/{job_id}/result", "POST", {"result": {"found": True}}, token=dev2["device_token"])
assert code == 403, "only claiming device may post result"

# revoke: token stops working immediately
code, _ = call("/api/devices/revoke", "POST", {"device_id": dev["device_id"]}, admin=ADMIN)
assert code == 200
code, _ = call("/api/jobs/poll", token=token); assert code == 401, "revoked token rejected"
code, _ = call("/api/heartbeat", "POST", {}, token=token); assert code == 401
try:
    sync_os.poll_once(cfg); assert False, "revoked client poll must fail"
except urllib.error.HTTPError as e:
    assert e.code == 401

server.shutdown()
print("ALL PHASE 2 TESTS PASS")
