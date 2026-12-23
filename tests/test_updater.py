"""V0.5.15: one-click update - check, apply preserving config/db, rollback."""
import io, os, sys, tempfile, zipfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import updater

def make_zip(version, extra=None, bad=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cardflow-sync-os-main/sync_os.py",
                   f'VERSION = "{version} Alpha"\n' + ("def broken(:\n" if bad else ""))
        z.writestr("cardflow-sync-os-main/updater.py", "# updater\n")
        z.writestr("cardflow-sync-os-main/cardflow_live.py", "# live\n")
        z.writestr("cardflow-sync-os-main/dashboard_auth.py", "# auth\n")
        z.writestr("cardflow-sync-os-main/start_all.py", "# start\n")
        z.writestr("cardflow-sync-os-main/sync_os_live_config.json", '{"token":"EVIL"}')
        z.writestr("cardflow-sync-os-main/sync_os.db", "EVILDB")
        for k, v in (extra or {}).items():
            z.writestr("cardflow-sync-os-main/" + k, v)
    return buf.getvalue()

with tempfile.TemporaryDirectory() as base:
    open(os.path.join(base, "sync_os.py"), "w").write('VERSION = "0.5.14 Alpha"\n')
    open(os.path.join(base, "sync_os_live_config.json"), "w").write('{"token":"KEEP"}')
    open(os.path.join(base, "sync_os.db"), "w").write("KEEPDB")
    # check_latest with stub fetch
    info = updater.check_latest(fetch=lambda u, timeout=30: b'VERSION = "0.5.15 Alpha"')
    # current reads real BASE; just check parsing/compare logic
    assert info["latest"] == "0.5.15"
    assert updater.version_tuple("0.5.15") > updater.version_tuple("0.5.14")
    assert updater.version_tuple("0.5.9") < updater.version_tuple("0.5.14")
    # apply: preserves config/db, writes code, makes backup
    r = updater.apply_zip(base, make_zip("0.5.15", {"newfile.txt": "hi"}))
    assert r["version"] == "0.5.15" and os.path.exists(r["backup"]), r
    assert open(os.path.join(base, "sync_os_live_config.json")).read() == '{"token":"KEEP"}'
    assert open(os.path.join(base, "sync_os.db")).read() == "KEEPDB"
    assert "0.5.15" in open(os.path.join(base, "sync_os.py")).read()
    assert open(os.path.join(base, "newfile.txt")).read() == "hi"
    # bad zip: rejected before touching anything
    try:
        updater.apply_zip(base, make_zip("0.5.17", bad=True)); assert False
    except SyntaxError:
        pass
    assert "0.5.15" in open(os.path.join(base, "sync_os.py")).read()
    # zip-slip rejected + rollback
    try:
        updater.apply_zip(base, make_zip("0.5.17", {"../evil.txt": "x"})); assert False
    except ValueError:
        pass
    assert not os.path.exists(os.path.join(os.path.dirname(base), "evil.txt"))
    assert "0.5.15" in open(os.path.join(base, "sync_os.py")).read()
print("test_updater ALL PASS")
