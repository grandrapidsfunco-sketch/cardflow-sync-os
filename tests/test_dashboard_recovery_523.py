"""V0.5.23: Update now must never strand the dashboard on the token
prompt (Dustin lockout after V0.5.22: old tab had no token, START
file not at hand). Restart helper reopens the private link, the
browser remembers it, recovery words use Windows search."""
import io, os, sys, tempfile, urllib.parse, zipfile

BASE = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, BASE)
tmp = tempfile.mkdtemp()
os.environ["SYNC_OS_DB"] = os.path.join(tmp, "sync_os.db")
os.environ.pop("SYNC_OS_DASHBOARD_TOKEN", None)
os.environ.pop("SYNC_OS_DASHBOARD_TOKEN_FILE", None)
os.environ.pop("SYNC_OS_NO_BROWSER", None)
import dashboard_auth, sync_os, updater

assert sync_os.VERSION == "0.5.23 Alpha"
assert dashboard_auth.VERSION == "0.5.23"

# Page: remembers token in this browser profile, plain recovery,
# update flow stores token + waits for new version + refreshes.
page = sync_os.PAGE
assert "localStorage.setItem('sync_os_token'" in page
assert "localStorage.getItem('sync_os_token')" in page
assert "Update now did not remove" in page
assert "Windows key" in page and "START-CARDFLOW-SYNC-OS.bat" in page
assert "waitForUpdate" in page and "d.dashboard_token" in page
assert "reopen" in page and "by itself" in page
print("page recovery PASS")

# dashboard_url: token only in fragment, URL-encoded, file preserved.
with tempfile.TemporaryDirectory() as d:
    url = dashboard_auth.dashboard_url(8765, d)
    assert url.startswith("http://127.0.0.1:8765/#token="), url
    token = urllib.parse.unquote(url.split("#token=", 1)[1])
    assert token == dashboard_auth.ensure_token(d)
    assert token not in url.split("#", 1)[0]
    assert dashboard_auth.dashboard_url(8765, d) == url  # stable
print("dashboard_url PASS")

# Restart helper: relaunches, waits for health, opens private link.
with tempfile.TemporaryDirectory() as d:
    opened, launched = [], []
    health = iter([False, True])
    ok = updater._restart_helper(
        424242, port=8765, base=d,
        popen=lambda *a, **k: launched.append((a, k)),
        opener=lambda url, new=0: opened.append((url, new)),
        sleep=lambda *_: None,
        pid_alive=lambda pid: False,
        healthy=lambda port: next(health))
    assert ok is True
    assert launched and launched[0][0][0][1].endswith("sync_os.py")
    assert opened == [(dashboard_auth.dashboard_url(8765, d), 0)], opened
    # Token never in launch argv / restart log.
    assert dashboard_auth.ensure_token(d) not in str(launched)
    log = open(os.path.join(d, "sync_os_update_restart.log"), "rb").read()
    assert dashboard_auth.ensure_token(d).encode() not in log
    # Old-version spawn shape (pid only, no port) still reopens.
    opened.clear()
    ok = updater._restart_helper(
        424242, base=d, popen=lambda *a, **k: None,
        opener=lambda url, new=0: opened.append(url),
        sleep=lambda *_: None, pid_alive=lambda pid: False,
        healthy=lambda port: True)
    assert ok and opened[0].startswith("http://127.0.0.1:8765/#token=")
print("restart helper PASS")

# Update ZIP keeps/writes the START file and preserves the token, so
# "I don't have the file because we did Update now" cannot recur.
def make_zip(version):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cardflow-sync-os-main/sync_os.py",
                   f'VERSION = "{version} Alpha"\n')
        for fn in ("cardflow_live.py", "dashboard_auth.py",
                   "updater.py", "start_all.py"):
            z.writestr("cardflow-sync-os-main/" + fn, "# x\n")
        z.writestr("cardflow-sync-os-main/START-CARDFLOW-SYNC-OS.bat",
                   "@echo off\npython start_all.py\n")
        z.writestr("cardflow-sync-os-main/sync_os_dashboard_token.txt",
                   "EVIL")
    return buf.getvalue()

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d, "sync_os.py"), "w").write(
        'VERSION = "0.5.22 Alpha"\n')
    open(os.path.join(d, "sync_os_dashboard_token.txt"), "w").write("KEEP")
    r = updater.apply_zip(d, make_zip("0.5.23"),
                          expected_version="0.5.23")
    assert r["version"] == "0.5.23"
    assert os.path.exists(os.path.join(d, "START-CARDFLOW-SYNC-OS.bat"))
    assert open(os.path.join(
        d, "sync_os_dashboard_token.txt")).read() == "KEEP"
print("update keeps START + token PASS")
print("test_dashboard_recovery_523 ALL PASS")
