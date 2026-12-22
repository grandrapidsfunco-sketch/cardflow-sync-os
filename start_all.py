#!/usr/bin/env python3
"""One-click local start for CardFlow Sync OS Phase 2 test connection.

Double-click START-CARDFLOW-SYNC-OS.bat (Windows) or run: python start_all.py

What it does, with NO typing and NO keys to remember:
1. Creates local_test_key.txt once (random, private, gitignored) and reuses it.
   This key is ONLY for the isolated local test server on this computer.
   It is not a production credential and never leaves this machine.
2. Starts the isolated test server in the background if it is not running.
3. Registers this computer as a device if needed (or re-registers if the
   saved device token is rejected), saving sync_os_config.json.
4. Starts Sync OS in the background if it is not running.
5. Opens the dashboard in the browser.

Real/production security is unchanged: device tokens are random, only their
SHA-256 hash is stored server-side, tokens are revocable and limited to
heartbeat/poll/result. Production will not use a local key file.
"""
import argparse, json, os, secrets, subprocess, sys, time, urllib.error, urllib.request, webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))
KEY_PATH = os.environ.get("SYNC_OS_LOCAL_TEST_KEY_FILE",
                          os.path.join(BASE, "local_test_key.txt"))
CONFIG_PATH = os.environ.get("SYNC_OS_CONFIG",
                             os.path.join(BASE, "sync_os_config.json"))
TEST_PORT = int(os.environ.get("SYNC_OS_TEST_PORT", "8766"))
DASH_PORT = int(os.environ.get("SYNC_OS_PORT", "8765"))
TEST_URL = f"http://127.0.0.1:{TEST_PORT}"
DASH_URL = f"http://127.0.0.1:{DASH_PORT}"


class StartError(Exception):
    pass


def ensure_key(path=None):
    """Return the local test key, generating and storing it once if needed."""
    path = path or KEY_PATH
    if os.path.exists(path):
        with open(path) as f:
            key = f.read().strip()
        if len(key) >= 32:
            return key
    key = secrets.token_urlsafe(48)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(key + "\n")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)
    return key


def _call(url, path, method="GET", data=None, headers=None, timeout=5):
    req = urllib.request.Request(url.rstrip("/") + path, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=body, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception:
        return None, {}


def _healthy(url):
    code, obj = _call(url, "/api/health", timeout=2)
    return code == 200 and bool(obj.get("ok"))


def _admin_ok(key, url=None):
    code, _ = _call(url or TEST_URL, "/api/stats",
                    headers={"X-Admin-Key": key}, timeout=3)
    return code == 200


def _spawn(script, env_extra, log_name):
    env = dict(os.environ)
    env.update(env_extra)
    log = open(os.path.join(BASE, log_name), "ab")
    kwargs = dict(cwd=BASE, env=env, stdout=log, stderr=subprocess.STDOUT)
    if os.name == "nt":
        # Own minimized console window: keeps running after this launcher
        # closes, but stays out of the way.
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 6  # SW_MINIMIZE
        kwargs["startupinfo"] = startup
        kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([sys.executable, os.path.join(BASE, script)], **kwargs)


def _wait_healthy(url, proc, label, seconds=15):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if _healthy(url):
            return
        if proc is not None and proc.poll() is not None:
            raise StartError(f"{label} stopped while starting. "
                             f"Check the log file in this folder.")
        time.sleep(0.25)
    raise StartError(f"{label} did not start in time. "
                     f"Check the log file in this folder.")


def ensure_test_server(key):
    """Start the isolated test server if needed. Returns process or None."""
    if _healthy(TEST_URL):
        if _admin_ok(key):
            print("Test server: already running.")
            return None
        raise StartError(
            "An OLD test server window is still open from the earlier setup, "
            "and it is using a different key.\n"
            "Close the old black windows, then double-click "
            "START-CARDFLOW-SYNC-OS.bat again. No key to type.")
    print("Test server: starting in the background...")
    proc = _spawn("test_server.py",
                  {"SYNC_OS_TEST_ADMIN_KEY": key,
                   "SYNC_OS_TEST_PORT": str(TEST_PORT)},
                  "local_test_server.log")
    _wait_healthy(TEST_URL, proc, "Test server")
    if not _admin_ok(key):
        raise StartError("Test server started but did not accept the local "
                         "key. Close old black windows and try again.")
    print("Test server: running.")
    return proc


def ensure_registered(key, name="Dustin-PC"):
    """Register this computer if needed; re-register if token is rejected."""
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH) as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
    if cfg.get("device_token"):
        code, _ = _call(TEST_URL, "/api/heartbeat", "POST", {},
                        {"Authorization": "Bearer " + cfg["device_token"]})
        if code == 200:
            # Keep server_url pointed at the local test server.
            if cfg.get("server_url") != TEST_URL:
                cfg["server_url"] = TEST_URL
                with open(CONFIG_PATH, "w") as f:
                    json.dump(cfg, f, indent=2)
            print(f"Device: already registered ({cfg.get('device_name') or name}).")
            return cfg
        print("Device: saved sign-in was rejected, registering again...")
    else:
        print("Device: registering this computer...")
    code, out = _call(TEST_URL, "/api/devices/register", "POST",
                      {"name": name}, {"X-Admin-Key": key})
    if code != 201 or not out.get("device_token"):
        raise StartError(f"Registration failed (HTTP {code}). "
                         "Close old black windows and try again.")
    cfg = {"server_url": TEST_URL, "device_id": out["device_id"],
           "device_token": out["device_token"], "device_name": name}
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except Exception:
        pass
    print(f"Device: registered as {name}.")
    return cfg


def ensure_sync_os():
    """Start Sync OS if needed. Returns process or None."""
    if _healthy(DASH_URL):
        print("Sync OS: already running.")
        return None
    print("Sync OS: starting in the background...")
    proc = _spawn("sync_os.py",
                  {"SYNC_OS_PORT": str(DASH_PORT),
                   "SYNC_OS_CONFIG": CONFIG_PATH},
                  "local_sync_os.log")
    _wait_healthy(DASH_URL, proc, "Sync OS")
    print("Sync OS: running.")
    return proc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--test-server-only", action="store_true")
    ap.add_argument("--name", default="Dustin-PC")
    args = ap.parse_args()
    print("CardFlow Sync OS - one-click start (isolated test, not live CardFlow)")
    print("No keys to type. Everything below is automatic.")
    print()
    try:
        key = ensure_key()
        ensure_test_server(key)
        if args.test_server_only:
            print("Test server is running in the background.")
            return 0
        ensure_registered(key, args.name)
        ensure_sync_os()
    except StartError as e:
        print()
        print("Could not finish:")
        print(e)
        return 1
    print()
    print(f"Dashboard: {DASH_URL}")
    print("Both parts keep running in the background (minimized).")
    print("You can close this window.")
    if not args.no_browser:
        webbrowser.open(DASH_URL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
