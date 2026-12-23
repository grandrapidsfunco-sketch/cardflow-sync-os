#!/usr/bin/env python3
"""One-click self-update for CardFlow Sync OS (V0.5.24).

Dashboard "Update" card -> Check for update -> Update now.
Downloads the GitHub main ZIP, backs up current code, replaces code files
only, preserves pairing config/token, database, cache and logs, then
restarts. If anything fails after replacing starts, the backup is restored.
Stdlib only. Never touches preserved files.

V0.5.22 audit fixes: the ZIP must be a strictly NEWER version than the
installed one (never a downgrade, never the same), must match the
version the check just showed, download/ZIP/entry sizes are capped,
paths/duplicates/symlinks are validated before anything is touched,
and only one update can run at a time (single-flight).

V0.5.23 lockout fix: the restart helper relaunches Sync OS and then
reopens the dashboard with its private #token link by itself. The
V0.5.22 update stranded the already-open tab (which had no token yet)
on a prompt telling Dustin to find the START file; Update now must
never require hunting for that file. The token is read from its
preserved file at reopen time and is never a process argument/log.
"""
import io, os, re, shutil, stat, subprocess, sys, threading, time
import urllib.error, urllib.parse, urllib.request, webbrowser, zipfile

import dashboard_auth

REPO = "grandrapidsfunco-sketch/cardflow-sync-os"
RAW_VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/sync_os.py"
ZIP_URL = f"https://github.com/{REPO}/archive/refs/heads/main.zip"
BASE = os.path.dirname(os.path.abspath(__file__))

# Never overwritten/deleted by an update (pairing, data, local state).
PRESERVE_NAMES = {"sync_os_live_config.json", "sync_os_config.json",
                  "local_test_key.txt", "sync_os_catalog_cache.json",
                  "sync_os_dashboard_token.txt"}
# Size caps (real ZIP is ~0.25 MB; these are generous but finite).
MAX_ZIP_BYTES = 25 * 1024 * 1024        # downloaded ZIP
MAX_VERSION_FILE_BYTES = 2 * 1024 * 1024  # raw sync_os.py version check
MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_ENTRY_BYTES = 16 * 1024 * 1024
REQUIRED_FILES = ("sync_os.py", "cardflow_live.py", "dashboard_auth.py",
                  "updater.py", "start_all.py")
_UPDATE_LOCK = threading.Lock()  # single-flight: one update at a time
PRESERVE_SUFFIXES = (".db", ".db-wal", ".db-shm", ".log")
PRESERVE_DIRS = {"backups", "__pycache__", ".git"}


def parse_version(text):
    m = re.search(r'VERSION\s*=\s*"([0-9]+(?:\.[0-9]+)*)', text or "")
    return m.group(1) if m else None


def version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def current_version(base=BASE):
    try:
        with open(os.path.join(base, "sync_os.py"), encoding="utf-8") as f:
            return parse_version(f.read()) or "0.0.0"
    except Exception:
        return "0.0.0"


_FETCH_HOSTS = {"github.com", "raw.githubusercontent.com",
                "codeload.github.com"}


class _GitHubRedirects(urllib.request.HTTPRedirectHandler):
    # GitHub ZIP downloads redirect github.com -> codeload.github.com.
    # Follow only HTTPS redirects inside GitHub's own hosts.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlparse(newurl)
        if u.scheme != "https" or (u.hostname or "") not in _FETCH_HOSTS:
            raise urllib.error.HTTPError(newurl, code,
                                         "redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url, timeout=30, max_bytes=MAX_ZIP_BYTES):
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or (u.hostname or "") not in _FETCH_HOSTS:
        raise ValueError(f"Refusing to download an update from {url!r}; "
                         "updates only come from GitHub over HTTPS.")
    req = urllib.request.Request(url, headers={"User-Agent": "CardFlow-Sync-OS-Updater"})
    opener = urllib.request.build_opener(_GitHubRedirects)
    with opener.open(req, timeout=timeout) as r:
        declared = r.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise ValueError("Update download is too large "
                             f"({int(declared)} bytes, limit {max_bytes}); "
                             "nothing was changed.")
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Update download is too large "
                         f"(over {max_bytes} bytes); nothing was changed.")
    return data


def check_latest(fetch=_fetch, base=BASE):
    """Return {current, latest, update_available} or raise on network error."""
    try:
        try:
            raw = fetch(RAW_VERSION_URL, max_bytes=MAX_VERSION_FILE_BYTES)
        except TypeError:
            raw = fetch(RAW_VERSION_URL)
    except Exception as e:
        if "404" in str(e):
            raise ValueError("GitHub would not share the update (the code "
                             "repository is private). Make it public or "
                             "download the ZIP manually this time.")
        raise ValueError(f"Could not reach GitHub: {e}")
    latest = parse_version(raw.decode("utf-8", "replace"))
    if not latest:
        raise ValueError("Could not read the latest version from GitHub.")
    cur = current_version(base)
    return {"current": cur, "latest": latest,
            "update_available": version_tuple(latest) > version_tuple(cur)}


def _is_preserved(rel):
    parts = rel.replace("\\", "/").split("/")
    if any(p in PRESERVE_DIRS for p in parts):
        return True
    name = parts[-1]
    return name in PRESERVE_NAMES or name.endswith(PRESERVE_SUFFIXES)


def _zip_root(names):
    """GitHub ZIP wraps files in cardflow-sync-os-main/. Find that prefix."""
    for n in names:
        if n.endswith("/sync_os.py"):
            return n[: -len("sync_os.py")]
    if "sync_os.py" in names:
        return ""
    raise ValueError("Downloaded ZIP does not look like Sync OS (no sync_os.py).")


def _backup(base):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest_dir = os.path.join(base, "backups")
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, f"backup-v{current_version(base)}-{stamp}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in PRESERVE_DIRS]
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, base)
                if not _is_preserved(rel):
                    z.write(full, rel)
    return path


def _restore(base, backup_path):
    with zipfile.ZipFile(backup_path) as z:
        for name in z.namelist():
            if name.endswith("/") or _is_preserved(name):
                continue
            target = os.path.join(base, name)
            os.makedirs(os.path.dirname(target) or base, exist_ok=True)
            with z.open(name) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def _validate_zip(z, root, base, expected_version=None):
    """All checks that must pass BEFORE backup/write. Returns version."""
    infos = z.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ValueError(f"Update ZIP has too many files ({len(infos)}); "
                         "nothing was changed.")
    total = 0
    seen = set()
    for info in infos:
        name = info.filename
        if name in seen:
            raise ValueError(f"Update ZIP lists {name} twice; "
                             "nothing was changed.")
        seen.add(name)
        if info.file_size > MAX_ENTRY_BYTES:
            raise ValueError(f"Update ZIP file {name} is too large "
                             f"({info.file_size} bytes); nothing was changed.")
        total += info.file_size
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("Update ZIP unpacks too large "
                             f"(over {MAX_UNCOMPRESSED_BYTES} bytes); "
                             "nothing was changed.")
        mode = (info.external_attr >> 16) & 0xFFFF
        if mode and stat.S_ISLNK(mode):
            raise ValueError(f"Update ZIP contains a link ({name}); "
                             "nothing was changed.")
        if not name.startswith(root) or name.endswith("/"):
            continue
        rel = name[len(root):]
        parts = rel.replace("\\", "/").split("/")
        if (not rel or rel.startswith("/") or ".." in parts
                or re.match(r"^[A-Za-z]:", rel)):
            raise ValueError(f"Unsafe path in ZIP: {rel}; "
                             "nothing was changed.")
        target = os.path.normpath(os.path.join(base, rel))
        if not target.startswith(os.path.normpath(base) + os.sep):
            raise ValueError(f"Unsafe path in ZIP: {rel}; "
                             "nothing was changed.")
    names = {i.filename for i in infos}
    for req in REQUIRED_FILES:
        if root + req not in names:
            raise ValueError(f"Update ZIP is missing {req}; "
                             "nothing was changed.")
    new_version = parse_version(
        z.read(root + "sync_os.py").decode("utf-8", "replace"))
    if not new_version:
        raise ValueError("Downloaded version could not be read; "
                         "nothing changed.")
    cur = current_version(base)
    if version_tuple(new_version) <= version_tuple(cur):
        raise ValueError(
            f"Refusing to install V{new_version} over V{cur}: updates "
            "must be newer, never the same or a downgrade. "
            "Nothing was changed.")
    if expected_version and version_tuple(new_version) != version_tuple(expected_version):
        raise ValueError(
            f"GitHub changed while updating (checked V{expected_version}, "
            f"downloaded V{new_version}). Nothing was changed; "
            "check for update again.")
    for name in names:
        if name.endswith(".py") and name.startswith(root):
            compile(z.read(name).decode("utf-8", "replace"), name, "exec")
    return new_version


def apply_zip(base, data, expected_version=None):
    """Replace code files from ZIP bytes. Returns {version, backup, files}.
    Raises (after rollback) on any failure. Preserved files untouched.
    Single-flight: a second concurrent update is refused plainly."""
    if len(data) > MAX_ZIP_BYTES:
        raise ValueError("Update ZIP is too large "
                         f"({len(data)} bytes, limit {MAX_ZIP_BYTES}); "
                         "nothing was changed.")
    if not _UPDATE_LOCK.acquire(blocking=False):
        raise ValueError("An update is already running - wait for it to "
                         "finish and restart. Nothing else was changed.")
    try:
        return _apply_zip_locked(base, data, expected_version)
    finally:
        _UPDATE_LOCK.release()


def _apply_zip_locked(base, data, expected_version=None):
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    root = _zip_root(names)
    # Validate before touching anything: newer version, caps, safe
    # paths, required files, code compiles.
    new_version = _validate_zip(z, root, base, expected_version)
    backup = _backup(base)
    written = 0
    try:
        for name in names:
            if not name.startswith(root) or name.endswith("/"):
                continue
            rel = name[len(root):]
            if not rel or _is_preserved(rel):
                continue
            target = os.path.normpath(os.path.join(base, rel))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(name) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 256)
            written += 1
        # Post-check: installed code compiles.
        for fn in REQUIRED_FILES:
            if fn.endswith(".py"):
                compile(open(os.path.join(base, fn), encoding="utf-8").read(),
                        fn, "exec")
    except Exception:
        _restore(base, backup)
        raise
    return {"version": new_version, "backup": backup, "files": written}


def download_and_apply(base=BASE, fetch=_fetch):
    info = check_latest(fetch, base=base)
    if not info["update_available"]:
        return {**info, "applied": False}
    try:
        data = fetch(ZIP_URL, timeout=120, max_bytes=MAX_ZIP_BYTES)
    except TypeError:
        data = fetch(ZIP_URL, timeout=120)
    # Install exactly the version the check showed, and only if newer.
    result = apply_zip(base, data, expected_version=info["latest"])
    return {**info, **result, "applied": True}


def _dashboard_port(port=None):
    try:
        return int(port or os.environ.get("SYNC_OS_PORT") or 8765)
    except Exception:
        return 8765


def restart(base=BASE, port=None):
    """Spawn a helper that relaunches sync_os.py after this process exits,
    then exit. Helper inherits env (config paths/port from start_all)
    and reopens the private dashboard link once the new version is up.
    Only the port rides in argv - never the dashboard token."""
    helper = [sys.executable, os.path.join(base, "updater.py"),
              "--restart-helper", str(os.getpid()),
              str(_dashboard_port(port))]
    kwargs = {"cwd": base, "env": dict(os.environ)}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(helper, **kwargs)
    time.sleep(0.5)
    os._exit(0)


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _dashboard_healthy(port):
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(port)}/api/health")
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _restart_helper(old_pid, port=None, base=BASE, popen=subprocess.Popen,
                    opener=webbrowser.open, sleep=time.sleep,
                    pid_alive=_pid_alive, healthy=_dashboard_healthy):
    """Wait for the old process, relaunch Sync OS, then reopen the
    dashboard with its private link (V0.5.23: no START-file hunt
    after Update now). Returns True when the browser was opened."""
    port = _dashboard_port(port)
    # Wait for old process to exit (port frees), then relaunch dashboard.
    for _ in range(60):
        if not pid_alive(old_pid):
            break
        sleep(0.5)
    sleep(1)
    log = open(os.path.join(base, "sync_os_update_restart.log"), "ab")
    popen([sys.executable, os.path.join(base, "sync_os.py")],
          cwd=base, env=dict(os.environ), stdout=log, stderr=log)
    if os.environ.get("SYNC_OS_NO_BROWSER") == "1":
        return False
    # Wait until the new version answers, then open the private link.
    # The token comes from its preserved file and rides only in the
    # URL fragment; it is never logged or passed as an argument.
    for _ in range(60):
        if healthy(port):
            try:
                opener(dashboard_auth.dashboard_url(port, base), new=0)
                return True
            except Exception:
                return False
        sleep(0.5)
    return False


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--restart-helper":
        # Older versions spawn us with just the pid; port then comes
        # from SYNC_OS_PORT / the 8765 default, and we still reopen
        # the private dashboard link for them.
        _restart_helper(int(sys.argv[2]),
                        int(sys.argv[3]) if len(sys.argv) > 3 else None)
    else:
        print(check_latest())
