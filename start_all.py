#!/usr/bin/env python3
"""One-click start for CardFlow Sync OS V0.5.22 - LIVE CardFlow by default.

Double-click START-CARDFLOW-SYNC-OS.bat (Windows) or run: python start_all.py

Live flow (default):
1. If this computer is not paired yet, it asks ONCE, in plain words, for the
   pairing code shown in CardFlow More/Admin settings. Type it, press Enter.
   No admin keys, nothing else to invent or remember.
2. It pairs against live CardFlow and saves the device token in
   sync_os_live_config.json (gitignored, never share/commit it).
3. Starts Sync OS polling live CardFlow in the background, opens dashboard.
Later runs reuse the saved pairing - no typing at all. Wrong/expired code
and "tables not set up yet" (503) get plain-words messages, not HTTP codes.

Isolated test mode (never touches live CardFlow):
  python start_all.py --test        (or SYNC_OS_MODE=test)
That is the old Phase 2 flow: local test key file + test server + register.
"""
import argparse, json, os, secrets, subprocess, sys, time, urllib.error, urllib.request, webbrowser

import cardflow_live
import dashboard_auth

VERSION = "0.5.22"

BASE = os.path.dirname(os.path.abspath(__file__))
KEY_PATH = os.environ.get("SYNC_OS_LOCAL_TEST_KEY_FILE",
                          os.path.join(BASE, "local_test_key.txt"))
CONFIG_PATH = os.environ.get("SYNC_OS_CONFIG",
                             os.path.join(BASE, "sync_os_config.json"))
LIVE_CONFIG_PATH = os.environ.get(
    "SYNC_OS_LIVE_CONFIG", os.path.join(BASE, "sync_os_live_config.json"))
LIVE_URL = os.environ.get("SYNC_OS_LIVE_URL", cardflow_live.LIVE_URL).rstrip("/")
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


def _dashboard_mode():
    code, obj = _call(DASH_URL, "/api/health", timeout=2)
    if code == 200 and obj.get("ok"):
        return obj.get("mode") or "unknown"
    return None


def ensure_sync_os(config_path=None, mode="test"):
    """Start Sync OS if needed (polling per config_path/mode).
    Returns process or None. Refuses to silently reuse a dashboard that is
    running in the other mode (live vs test)."""
    config_path = config_path or CONFIG_PATH
    running = _dashboard_mode()
    if running is not None:
        if running in (mode, "unknown"):
            print("Sync OS: already running.")
            return None
        raise StartError(
            f"Sync OS is already running in {running} mode, and this start "
            f"asked for {mode} mode.\nClose the old black/minimized Sync OS "
            "windows, then double-click START-CARDFLOW-SYNC-OS.bat again.")
    print("Sync OS: starting in the background...")
    proc = _spawn("sync_os.py",
                  {"SYNC_OS_PORT": str(DASH_PORT),
                   "SYNC_OS_CONFIG": config_path,
                   "SYNC_OS_MODE": mode},
                  "local_sync_os.log")
    _wait_healthy(DASH_URL, proc, "Sync OS")
    print("Sync OS: running.")
    return proc


def ensure_live_paired(name="Dustin-PC", code=None, input_fn=input,
                       server_url=None, config_path=None):
    """Reuse the saved live pairing, or pair once with a typed code.
    Returns live config dict. Raises StartError in plain words."""
    server_url = (server_url or LIVE_URL).rstrip("/")
    if not cardflow_live.is_allowed_live_url(server_url):
        raise StartError(
            "Sync OS will only pair with the real CardFlow address "
            "(https://cardflow-beta-production.up.railway.app). The "
            f"configured address ({server_url}) is not that, so no "
            "pairing code or token was sent. Remove any "
            "SYNC_OS_LIVE_URL / --server-url override and "
            "double-click START again.")
    config_path = config_path or LIVE_CONFIG_PATH
    cfg = cardflow_live.load_config_file(config_path)
    if cardflow_live.is_live_config(cfg):
        if cfg.get("server_url") != server_url:
            cfg = {}  # paired against a different server: pair fresh
        else:
            status, obj = cardflow_live.heartbeat(cfg, server_url)
            if status == 200:
                print(f"Live CardFlow: already paired as "
                      f"{cfg.get('device_name') or name}"
                      + (f" (owner: {cfg['owner']})" if cfg.get("owner") else "")
                      + ". No code needed.")
                return cfg
            if status == 503:
                print("Live CardFlow: " +
                      cardflow_live.friendly_error(503, obj))
                print("Starting anyway - Sync OS will keep trying and the "
                      "dashboard will say when it connects.")
                return cfg
            if status is None:
                print("Live CardFlow: could not reach the server to check "
                      "the saved pairing. Starting anyway - Sync OS will "
                      "keep trying; check the dashboard connection line.")
                return cfg
            print("Live CardFlow: saved sign-in was rejected, so this "
                  "computer needs a fresh pairing code.")
            cfg = {}
    # Pair once: code from flag/env (automation) or typed at the prompt.
    attempts = 0
    while True:
        attempts += 1
        if code is None:
            print()
            print("One-time pairing with live CardFlow")
            print("1. Open CardFlow and go to More/Admin settings.")
            print("2. Find the Sync OS pairing code there.")
            print("3. Type it here exactly as shown, then press Enter.")
            print("   (Leave it blank and press Enter to cancel. "
                  "You only do this once.)")
            try:
                typed = input_fn("Pairing code: ")
            except (EOFError, KeyboardInterrupt):
                raise StartError("Pairing cancelled. Nothing was changed. "
                                 "Double-click START again when you have "
                                 "the code from CardFlow More/Admin settings.")
            typed = (typed or "").strip()
            if not typed:
                raise StartError("Pairing cancelled - no code typed. "
                                 "Nothing was changed. Double-click START "
                                 "again when you have the code from "
                                 "CardFlow More/Admin settings.")
        else:
            typed = code
        try:
            cfg = cardflow_live.pair(typed, name=name, server=server_url)
        except cardflow_live.PairError as e:
            if e.retryable and code is None and attempts < 3:
                print()
                print(e)
                print("Try again with a fresh code "
                      f"({3 - attempts} tries left).")
                continue
            raise StartError(str(e))
        cardflow_live.save_config_file(config_path, cfg)
        print(f"Live CardFlow: paired as {name}"
              + (f" (owner: {cfg['owner']})" if cfg.get("owner") else "")
              + ". Saved on this computer - no code needed next time.")
        return cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--test", action="store_true",
                    help="isolated test mode (never touches live CardFlow)")
    ap.add_argument("--test-server-only", action="store_true")
    ap.add_argument("--name", default="Dustin-PC")
    ap.add_argument("--pair-code", default=None,
                    help="pairing code (normally typed at the prompt once)")
    ap.add_argument("--server-url", default=None,
                    help="live CardFlow URL override (testing)")
    args = ap.parse_args()
    test_mode = (args.test or args.test_server_only
                 or os.environ.get("SYNC_OS_MODE", "").lower() == "test"
                 or os.environ.get("SYNC_OS_TEST") == "1")
    try:
        if test_mode:
            print("CardFlow Sync OS - ISOLATED TEST mode "
                  "(not live CardFlow)")
            print("No keys to type. Everything below is automatic.")
            print()
            key = ensure_key()
            ensure_test_server(key)
            if args.test_server_only:
                print("Test server is running in the background.")
                return 0
            ensure_registered(key, args.name)
            ensure_sync_os(CONFIG_PATH, mode="test")
        else:
            print(f"CardFlow Sync OS V{VERSION} - live CardFlow")
            print("TCG (TCGCSV feed) is primary for identity + price; "
                  "other sources are gap-fill only.")
            print()
            code = args.pair_code or os.environ.get("SYNC_OS_PAIRING_CODE")
            ensure_live_paired(args.name, code=code,
                               server_url=args.server_url)
            ensure_sync_os(LIVE_CONFIG_PATH, mode="live")
    except StartError as e:
        print()
        print("Could not finish:")
        print(e)
        return 1
    print()
    print(f"Dashboard: {DASH_URL} (opening with its private link - "
          "that link is what stops other websites controlling Sync OS; "
          "always open it from this START file, not an old bookmark)")
    print("Sync OS keeps running in the background (minimized) and polls "
          + ("the test server." if test_mode else "live CardFlow."))
    print("You can close this window.")
    if not args.no_browser:
        # Token rides in the #fragment: browsers never send it to a
        # server, and the page strips it from the address bar.
        webbrowser.open(DASH_URL + "/#token=" + dashboard_auth.ensure_token(BASE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
