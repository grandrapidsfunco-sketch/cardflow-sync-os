"""One-click start tests: no typing, local key file, stale server, re-register."""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request

BASE = os.path.join(os.path.dirname(__file__), "..")
tmp = tempfile.mkdtemp()


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]; s.close(); return p


TEST_PORT, DASH_PORT = free_port(), free_port()
env = dict(os.environ,
           SYNC_OS_TEST_PORT=str(TEST_PORT), SYNC_OS_PORT=str(DASH_PORT),
           SYNC_OS_LOCAL_TEST_KEY_FILE=os.path.join(tmp, "local_test_key.txt"),
           SYNC_OS_CONFIG=os.path.join(tmp, "sync_os_config.json"),
           SYNC_OS_TEST_DB=os.path.join(tmp, "test_server.db"),
           SYNC_OS_DB=os.path.join(tmp, "sync_os.db"))
sys.path.insert(0, BASE)
for k, v in env.items():
    os.environ[k] = v
import start_all

procs = []
try:
    # 1. Key file: generated once, reused, long/random, not printed anywhere.
    k1 = start_all.ensure_key()
    k2 = start_all.ensure_key()
    assert k1 == k2 and len(k1) >= 32
    assert open(env["SYNC_OS_LOCAL_TEST_KEY_FILE"]).read().strip() == k1

    # 2. Full one-click flow with zero input.
    procs.append(start_all.ensure_test_server(k1))
    cfg = start_all.ensure_registered(k1)
    assert cfg["device_token"] and cfg["server_url"] == start_all.TEST_URL
    procs.append(start_all.ensure_sync_os())
    assert start_all._healthy(start_all.DASH_URL)

    # 3. Second run: everything already running/registered, no duplicates.
    assert start_all.ensure_test_server(k1) is None
    cfg2 = start_all.ensure_registered(k1)
    assert cfg2["device_id"] == cfg["device_id"], "no re-register on 2nd run"
    assert start_all.ensure_sync_os() is None

    # 4. Submit a job with the key file (what submit-test-job.bat does),
    #    Sync OS client loop picks it up and posts the result back.
    code, job = start_all._call(start_all.TEST_URL, "/api/jobs", "POST",
        {"payload": {"game": "Pokemon", "name": "Pikachu", "number": "049/198"},
         "priority": 1}, {"X-Admin-Key": k1})
    assert code == 201, (code, job)
    deadline = time.time() + 20
    done = 0
    while time.time() < deadline:
        code, st = start_all._call(start_all.TEST_URL, "/api/stats",
                                   headers={"X-Admin-Key": k1})
        done = st.get("counts", {}).get("done", 0)
        if done == 1:
            break
        time.sleep(0.5)
    assert done == 1, f"job not completed by Sync OS, stats={st}"

    # 5. Rejected saved token -> automatic re-register, no typing.
    bad = dict(cfg, device_token="revoked-or-wrong-token")
    with open(env["SYNC_OS_CONFIG"], "w") as f:
        json.dump(bad, f)
    cfg3 = start_all.ensure_registered(k1)
    assert cfg3["device_id"] != cfg["device_id"] and cfg3["device_token"]

    # 6. Wrong key against a running server -> plain stale-server error,
    #    never a bare 401 the user has to decode.
    try:
        start_all.ensure_test_server("wrong-key-that-is-long-enough-123456")
        assert False, "stale server must be reported"
    except start_all.StartError as e:
        assert "OLD test server" in str(e) and "No key to type" in str(e)

    # 7. Key file + config are gitignored.
    gi = open(os.path.join(BASE, ".gitignore")).read()
    assert "local_test_key.txt" in gi and "sync_os_config.json" in gi
finally:
    for p in procs:
        if p and p.poll() is None:
            p.terminate()
    # Spawned children of the launcher (test server / sync os) may outlive
    # the Popen handles above on some platforms; the ports are test-only.
print("ALL ONE-CLICK START TESTS PASS")
