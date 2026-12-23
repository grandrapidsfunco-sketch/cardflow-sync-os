#!/usr/bin/env python3
"""Submit a test lookup job to the ISOLATED test queue (admin key required).
Usage: python submit_test_job.py Pokemon Pikachu 049/198
Admin key from env, local_test_key.txt (one-click start), or hidden prompt.
"""
import getpass, json, os, sys, urllib.request
server = os.environ.get("SYNC_OS_TEST_SERVER", "http://localhost:8766")
import cardflow_live
if not cardflow_live.is_loopback_url(server):
    raise SystemExit("Refusing: the test admin key only goes to a "
                     f"loopback test server (got {server}).")
game, name, number, set_code, finish = (sys.argv[1:6] + ["Pokemon", "Pikachu", "049/198", "", "nonfoil"])[:5]
key = os.environ.get("SYNC_OS_TEST_ADMIN_KEY")
if not key:
    _kf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_test_key.txt")
    if os.path.exists(_kf):
        key = open(_kf).read().strip()
if not key:
    key = getpass.getpass("Admin key (hidden): ")
req = urllib.request.Request(server.rstrip("/") + "/api/jobs", method="POST",
    data=json.dumps({"payload": {"game": game, "name": name, "number": number, "set_code": set_code, "finish": finish}, "priority": 1}).encode())
req.add_header("Content-Type", "application/json"); req.add_header("X-Admin-Key", key)
with urllib.request.urlopen(req, timeout=10) as r:
    print(r.read().decode())
print("Watch the Sync OS dashboard: http://localhost:8765")
