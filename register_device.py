#!/usr/bin/env python3
"""Register this computer as a Sync OS device with the ISOLATED test server.

Run once:  python register_device.py --server http://localhost:8766 --name Dustin-PC
Asks for the admin key (hidden typing). Saves device id + token to
sync_os_config.json next to this file. The admin key is NOT saved.
The token is shown by the server once and stored only in that config file -
keep it private, never commit it to GitHub.
"""
import argparse, getpass, json, os, sys, urllib.request, urllib.error

import cardflow_live

BASE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default="http://localhost:8766")
    ap.add_argument("--name", default="Dustin-PC")
    args = ap.parse_args()
    if not cardflow_live.is_loopback_url(args.server):
        print("Refusing: the test admin key only goes to a loopback "
              f"test server (got {args.server}). Nothing was sent.")
        sys.exit(1)
    admin_key = os.environ.get("SYNC_OS_TEST_ADMIN_KEY")
    if not admin_key:
        _kf = os.path.join(BASE, "local_test_key.txt")
        if os.path.exists(_kf):
            admin_key = open(_kf).read().strip()
    if not admin_key:
        admin_key = getpass.getpass("Admin key (hidden): ")
    req = urllib.request.Request(args.server.rstrip("/") + "/api/devices/register",
                                 method="POST",
                                 data=json.dumps({"name": args.name}).encode())
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Admin-Key", admin_key)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print(f"Registration failed: HTTP {e.code} - check the admin key and server address.")
        sys.exit(1)
    except Exception as e:
        print(f"Could not reach test server at {args.server}: {e}")
        print("Start it first: python test_server.py")
        sys.exit(1)
    cfg = {"server_url": args.server, "device_id": out["device_id"],
           "device_token": out["device_token"], "device_name": args.name}
    path = os.path.join(BASE, "sync_os_config.json")
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2)
    print(f"Registered as {args.name} ({out['device_id']}).")
    print(f"Saved to {path} - keep private, do not share or commit.")
    print("Now start Sync OS: python sync_os.py  (dashboard http://localhost:8765)")


if __name__ == "__main__":
    main()
