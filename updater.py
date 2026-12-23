#!/usr/bin/env python3
"""One-click self-update for CardFlow Sync OS (V0.5.19).

Dashboard "Update" card -> Check for update -> Update now.
Downloads the GitHub main ZIP, backs up current code, replaces code files
only, preserves pairing config/token, database, cache and logs, then
restarts. If anything fails after replacing starts, the backup is restored.
Stdlib only. Never touches preserved files.
"""
import io, os, re, shutil, subprocess, sys, time, urllib.request, zipfile

REPO = "grandrapidsfunco-sketch/cardflow-sync-os"
RAW_VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/sync_os.py"
ZIP_URL = f"https://github.com/{REPO}/archive/refs/heads/main.zip"
BASE = os.path.dirname(os.path.abspath(__file__))

# Never overwritten/deleted by an update (pairing, data, local state).
PRESERVE_NAMES = {"sync_os_live_config.json", "sync_os_config.json",
                  "local_test_key.txt", "sync_os_catalog_cache.json"}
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


def _fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "CardFlow-Sync-OS-Updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check_latest(fetch=_fetch):
    """Return {current, latest, update_available} or raise on network error."""
    try:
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
    cur = current_version()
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


def apply_zip(base, data):
    """Replace code files from ZIP bytes. Returns {version, backup, files}.
    Raises (after rollback) on any failure. Preserved files untouched."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    root = _zip_root(names)
    # Validate before touching anything: version readable + code compiles.
    new_version = parse_version(z.read(root + "sync_os.py").decode("utf-8", "replace"))
    if not new_version:
        raise ValueError("Downloaded version could not be read; nothing changed.")
    for name in names:
        if name.endswith(".py") and name.startswith(root):
            compile(z.read(name).decode("utf-8", "replace"), name, "exec")
    backup = _backup(base)
    written = 0
    try:
        for name in names:
            if not name.startswith(root) or name.endswith("/"):
                continue
            rel = name[len(root):]
            if not rel or _is_preserved(rel):
                continue
            # Zip-slip guard.
            target = os.path.normpath(os.path.join(base, rel))
            if not target.startswith(os.path.normpath(base) + os.sep):
                raise ValueError(f"Unsafe path in ZIP: {rel}")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(name) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            written += 1
        # Post-check: installed code compiles.
        for fn in ("sync_os.py", "cardflow_live.py", "updater.py"):
            p = os.path.join(base, fn)
            if os.path.exists(p):
                compile(open(p, encoding="utf-8").read(), fn, "exec")
    except Exception:
        _restore(base, backup)
        raise
    return {"version": new_version, "backup": backup, "files": written}


def download_and_apply(base=BASE, fetch=_fetch):
    info = check_latest(fetch)
    if not info["update_available"]:
        return {**info, "applied": False}
    result = apply_zip(base, fetch(ZIP_URL, timeout=120))
    return {**info, **result, "applied": True}


def restart(base=BASE):
    """Spawn a helper that relaunches sync_os.py after this process exits,
    then exit. Helper inherits env (config paths/port from start_all)."""
    helper = [sys.executable, os.path.join(base, "updater.py"),
              "--restart-helper", str(os.getpid())]
    kwargs = {"cwd": base, "env": dict(os.environ)}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(helper, **kwargs)
    time.sleep(0.5)
    os._exit(0)


def _restart_helper(old_pid):
    # Wait for old process to exit (port frees), then relaunch dashboard.
    for _ in range(60):
        try:
            os.kill(old_pid, 0)
        except OSError:
            break
        time.sleep(0.5)
    time.sleep(1)
    log = open(os.path.join(BASE, "sync_os_update_restart.log"), "ab")
    subprocess.Popen([sys.executable, os.path.join(BASE, "sync_os.py")],
                     cwd=BASE, env=dict(os.environ), stdout=log, stderr=log)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--restart-helper":
        _restart_helper(int(sys.argv[2]))
    else:
        print(check_latest())
