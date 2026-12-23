#!/usr/bin/env python3
"""Local dashboard protection for CardFlow Sync OS (V0.5.23).

The dashboard binds to 127.0.0.1 only, but any website Dustin visits
could otherwise POST to http://localhost:8765 (CSRF / DNS rebinding)
and pause Sync OS, add jobs, or trigger an update. So:

- A random dashboard token lives in sync_os_dashboard_token.txt next
  to the app (created once, owner-only where the OS supports it,
  preserved across updates, gitignored - never share/commit it).
- START-CARDFLOW-SYNC-OS.bat and the updater's restart helper open
  the dashboard as http://127.0.0.1:8765/#token=<token>. The part
  after # (the fragment) is never sent to any server; the page reads
  it, keeps it in this browser profile's local storage, strips it
  from the address bar, and sends it as an X-Sync-OS-Token header on
  every dashboard request. Dustin types nothing, and an Update-now
  restart reopens the private link by itself instead of stranding
  the old tab on a token prompt (the V0.5.22 lockout).
- Opening plain http://localhost:8765 from a bookmark still loads the
  page shell (which contains no data). Once this browser has opened
  the private link once it remembers the token; otherwise every
  /api/ call needs it and the page explains in plain words how to
  find START with Windows search, or paste the token file's token.
- Host and Origin headers are checked too (DNS-rebinding / CSRF):
  Host must be a loopback name for this port, and a browser Origin,
  when present, must be this dashboard's own loopback origin.
"""
import hmac
import os
import secrets
import urllib.parse

VERSION = "0.5.23"
TOKEN_FILE = "sync_os_dashboard_token.txt"
TOKEN_HEADER = "X-Sync-OS-Token"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def token_path(base=None):
    env = os.environ.get("SYNC_OS_DASHBOARD_TOKEN_FILE")
    if env:
        return env
    base = base or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, TOKEN_FILE)


def ensure_token(base=None):
    """Return the dashboard token, creating the token file once."""
    env = os.environ.get("SYNC_OS_DASHBOARD_TOKEN", "").strip()
    if env:
        return env
    path = token_path(base)
    try:
        with open(path) as f:
            token = f.read().strip()
        if len(token) >= 32:
            return token
    except Exception:
        pass
    token = secrets.token_urlsafe(32)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(token + "\n")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)
    return token


def token_matches(given, expected):
    return bool(given) and bool(expected) and hmac.compare_digest(
        str(given), str(expected))


def host_ok(host_header, port):
    """Host must name this loopback dashboard (blocks DNS rebinding,
    where an evil site name resolves to 127.0.0.1)."""
    host = str(host_header or "").strip().lower()
    if not host:
        return False
    if host.startswith("["):  # [::1] or [::1]:8765
        name, _, rest = host[1:].partition("]")
        given_port = rest[1:] if rest.startswith(":") else ""
        if rest and not rest.startswith(":"):
            return False
    else:
        name, _, given_port = host.partition(":")
    if name not in LOOPBACK_HOSTS:
        return False
    return given_port in ("", str(port))


def origin_ok(origin_header, port):
    """A browser Origin, when sent, must be this dashboard itself.
    Absent Origin (non-browser local tools) is allowed only because
    the token header is still required on every /api/ call."""
    origin = str(origin_header or "").strip().lower()
    if not origin:
        return True
    return origin in {f"http://{h}:{port}" for h in LOOPBACK_HOSTS} | {
        "http://[::1]:%d" % port}


def dashboard_url(port, base=None):
    """Private dashboard link for START / the updater restart helper.

    The token rides only in the #fragment (never sent to a server,
    never put in a process argument or log line by callers)."""
    token = urllib.parse.quote(ensure_token(base), safe="")
    return f"http://127.0.0.1:{int(port)}/#token={token}"
