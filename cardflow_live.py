#!/usr/bin/env python3
"""Live CardFlow connection for Sync OS (V0.5.23).

Server contract (cardflow-beta V0.12.386):
  POST {LIVE_URL}/api/sync-os/pair      {code, name} -> {device_id, token, owner}
  POST {LIVE_URL}/api/sync-os/heartbeat Bearer token
  POST {LIVE_URL}/api/sync-os/poll      Bearer token -> {job: {...} | null}
  POST {LIVE_URL}/api/sync-os/result    Bearer token {job_id, result}

The pairing code is shown in CardFlow (More/Admin settings) and typed ONCE
on this computer. The returned device token is saved in a gitignored local
config file. No admin keys, ever. The isolated test mode does not use this
module's live endpoints.
"""
import json, os, urllib.error, urllib.parse, urllib.request

VERSION = "0.5.23"
# The pairing code and device token may ONLY ever be sent to this exact
# HTTPS host (V0.5.22 audit fix). A config/env/CLI server URL pointing
# anywhere else - plain HTTP, a look-alike subdomain, userinfo tricks,
# another port - is refused before anything is sent. Tests may add a
# loopback host to this set in-process; production never does.
ALLOWED_LIVE_HOSTS = {"cardflow-beta-production.up.railway.app"}


def is_allowed_live_url(url):
    try:
        u = urllib.parse.urlparse(str(url or ""))
        port = u.port
    except Exception:
        return False
    host = (u.hostname or "").lower()
    if host not in ALLOWED_LIVE_HOSTS:
        return False
    if u.username or u.password or u.query or u.fragment:
        return False
    if u.path not in ("", "/"):
        return False
    if host in ("127.0.0.1", "localhost", "::1"):  # test seam only
        return u.scheme in ("http", "https")
    return u.scheme == "https" and port in (None, 443)


def is_loopback_url(url):
    """Isolated test server only: loopback name, http/https, no userinfo."""
    try:
        u = urllib.parse.urlparse(str(url or ""))
        _ = u.port
    except Exception:
        return False
    return (u.scheme in ("http", "https")
            and (u.hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
            and not u.username and not u.password)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would happily re-send the Authorization header to whatever
    # host a redirect names. The CardFlow API never redirects: refuse.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(newurl, code,
                                     "redirect refused", headers, fp)


def urlopen_no_redirect(req, timeout=15):
    return urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)

LIVE_URL = os.environ.get(
    "SYNC_OS_LIVE_URL",
    "https://cardflow-beta-production.up.railway.app").rstrip("/")
USER_AGENT = f"CardFlowSyncOS/{VERSION} (Grand Rapids Fun Co.; live client)"

# Top-ten games scope (Dustin, 2026-12-22). TCGCSV primary identity+price
# is enabled for ALL ten (category IDs verified live 2026-12-22, see
# SOURCE-REGISTRY.md). Extra gap-fill sources stay disabled stubs until
# their own terms checks; they do not change the primary rules.
GAMES = [
    {"game": game,
     "catalog": "Same for every game: TCG feed card info - on",
     "pricing": "Same for every game: TCG feed price - on"}
    for game in ("Pokemon", "Magic", "Yu-Gi-Oh", "One Piece", "Lorcana",
                 "Digimon", "Weiss Schwarz", "Flesh and Blood",
                 "Star Wars Unlimited", "Dragon Ball")
]

# Identical process for every top-ten game (scan fields, data, pricing
# rules): no game is checked differently than another. Only exception:
# Yu-Gi-Oh search priority is exact printed number first, then title.
PIPELINE = [
    "1. TCGCSV feed - PRIMARY identity + price (exact name/set/number/finish)",
    "2. That game's gap-fill source, only if TCGCSV cannot verify "
    "(enabled only after its terms check; stubs fetch nothing)",
    "3. Manual review - nothing invented, no substitute printing/finish/condition",
]
PIPELINE_NOTE = ("Identical pipeline for all top-ten games. Only exception: "
                 "Yu-Gi-Oh number-first search priority.")


class PairError(Exception):
    """Pairing failed; str(e) is plain words safe to show Dustin."""
    def __init__(self, message, status=None, retryable=False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable  # True = typing a fresh code may fix it


def friendly_error(status, obj=None, action="pair"):
    """Plain-words message for a live-server failure. Never a bare HTTP code
    without an explanation, never a stack trace."""
    obj = obj or {}
    server_msg = str(obj.get("error") or obj.get("message") or "").strip()
    if status == 503:
        return ("CardFlow is not ready for Sync OS yet: the Sync OS tables "
                "are not set up on the server (503). Nothing is broken on "
                "this computer and no code was used up. Wait for Steve to "
                "say the server side is ready, then double-click START "
                "again." + (f" Server said: {server_msg}" if server_msg else ""))
    if action == "pair" and status in (400, 401, 403, 404, 410):
        return ("That pairing code was not accepted - it may be wrong, "
                "already used, or expired. In CardFlow, open More/Admin "
                "settings, get a fresh Sync OS pairing code, and type it "
                "exactly as shown." +
                (f" Server said: {server_msg}" if server_msg else ""))
    if status == 401:
        return ("Live CardFlow rejected this computer's sign-in (the device "
                "may have been removed). Run START again and type a new "
                "pairing code from CardFlow More/Admin settings.")
    if status is None:
        return ("Could not reach live CardFlow. Check this computer's "
                "internet connection, then double-click START again. "
                "Nothing was changed.")
    return (f"Live CardFlow answered with an error (HTTP {status})"
            + (f": {server_msg}" if server_msg else "")
            + ". Nothing was changed; try START again in a few minutes, "
              "and tell Steve if it keeps happening.")


def _call(server, path, method="POST", data=None, token=None, timeout=15):
    """Return (status, json_obj). status None = could not reach server."""
    if not is_allowed_live_url(server):
        raise ValueError(
            "Refusing to send the pairing code/device token anywhere "
            "except https://cardflow-beta-production.up.railway.app "
            f"(got {server!r}). Nothing was sent.")
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(server.rstrip("/") + path, method=method,
                                 data=body)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urlopen_no_redirect(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception:
        return None, {}


def pair(code, name="Dustin-PC", server=None):
    """Exchange a one-time pairing code for a device token.
    Returns the live config dict to save. Raises PairError (plain words)."""
    server = (server or LIVE_URL).rstrip("/")
    if not is_allowed_live_url(server):
        raise PairError(
            "Sync OS will only pair with the real CardFlow address "
            "(https://cardflow-beta-production.up.railway.app). The "
            f"configured address ({server}) is not that, so no pairing "
            "code was sent. Remove any SYNC_OS_LIVE_URL / --server-url "
            "override and double-click START again.")
    code = str(code or "").strip()
    if not code:
        raise PairError("No pairing code typed. Get one in CardFlow "
                        "More/Admin settings and type it here.",
                        retryable=True)
    status, obj = _call(server, "/api/sync-os/pair",
                        data={"code": code, "name": name})
    if status not in (200, 201):
        raise PairError(friendly_error(status, obj, action="pair"),
                        status=status,
                        retryable=status in (400, 401, 403, 404, 410))
    token = obj.get("token") or obj.get("device_token") or ""
    device_id = obj.get("device_id") or obj.get("id") or ""
    if not token or not device_id:
        raise PairError("CardFlow answered the pairing request but did not "
                        "send back a device sign-in. Nothing was saved; "
                        "try a fresh pairing code, and tell Steve if it "
                        "happens again.", status=status, retryable=True)
    return {"mode": "live", "server_url": server, "device_id": device_id,
            "device_token": token, "device_name": name,
            "owner": obj.get("owner") or ""}


def heartbeat(cfg, server=None):
    """(status, obj) for the saved live token. 200 = sign-in still good.
    A non-CardFlow address returns (None, {error}) and sends nothing."""
    target = server or cfg.get("server_url") or LIVE_URL
    if not is_allowed_live_url(target):
        return None, {"error": "server address is not the real CardFlow "
                               "HTTPS address; token not sent"}
    return _call(target,
                 "/api/sync-os/heartbeat", data={},
                 token=cfg.get("device_token") or cfg.get("token") or "")


def is_live_config(cfg):
    return bool(cfg and cfg.get("mode") == "live"
                and is_allowed_live_url(cfg.get("server_url"))
                and (cfg.get("device_token") or cfg.get("token")))


def load_config_file(path):
    if path and os.path.exists(path):
        try:
            with open(path) as f:
                cfg = json.load(f)
            return cfg if isinstance(cfg, dict) else {}
        except Exception:
            return {}
    return {}


def save_config_file(path, cfg):
    """Atomic save, owner-only where the OS supports it. The file holds the
    device token: it is gitignored and must never be shared or committed."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)
    return cfg
