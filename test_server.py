#!/usr/bin/env python3
"""CardFlow Sync OS Phase 2 - ISOLATED test queue server (simulated cloud).

This is NOT production CardFlow and NOT Supabase. It stands in for the future
CardFlow server-side job queue so device auth / poll / result can be tested
end to end without touching production.

Security model (same shape as the planned production design):
- Admin/service key (env SYNC_OS_TEST_ADMIN_KEY) registers/revokes devices
  and submits jobs. It never goes on the Sync OS device.
- Each device gets its own random token, shown once at registration.
  Only its SHA-256 hash is stored. Tokens are revocable per device.
- A device token can ONLY: heartbeat, poll (claim) jobs, post a result for
  a job it claimed. It cannot submit jobs, register devices, or read stats.
- HTTPS-ready: set SYNC_OS_TLS_CERT + SYNC_OS_TLS_KEY to serve TLS directly,
  or put it behind a TLS reverse proxy. Plain HTTP is for localhost testing.

Stdlib only.
"""
import hashlib, hmac, json, os, secrets, sqlite3, ssl, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

VERSION = "0.5.23 Alpha"
DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_server.db")


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class TestQueue:
    """Isolated test queue: devices + lookup jobs + results (SQLite)."""

    def __init__(self, db_path, admin_key):
        self.db_path = db_path
        self.admin_key = admin_key or ""
        self.lock = threading.Lock()
        c = self._db()
        c.executescript("""
        CREATE TABLE IF NOT EXISTS sync_devices(
          id TEXT PRIMARY KEY, name TEXT, token_hash TEXT, scopes TEXT,
          revoked INTEGER DEFAULT 0, created REAL, last_heartbeat REAL);
        CREATE TABLE IF NOT EXISTS lookup_jobs(
          id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, priority INTEGER, status TEXT,
          payload TEXT, claimed_by TEXT, created REAL, updated REAL);
        CREATE TABLE IF NOT EXISTS lookup_results(
          job_id TEXT PRIMARY KEY, device_id TEXT, result TEXT, created REAL);
        """)
        c.commit(); c.close()

    def _db(self):
        c = sqlite3.connect(self.db_path); c.row_factory = sqlite3.Row
        return c

    # --- auth ---
    def check_admin(self, key):
        return bool(self.admin_key) and bool(key) and hmac.compare_digest(key, self.admin_key)

    def auth_device(self, token):
        if not token:
            return None
        c = self._db()
        row = c.execute("SELECT * FROM sync_devices WHERE token_hash=? AND revoked=0",
                        (_hash(token),)).fetchone()
        c.close()
        return dict(row) if row else None

    # --- devices ---
    def register_device(self, name):
        device_id = "dev-" + uuid.uuid4().hex[:12]
        token = secrets.token_urlsafe(32)
        c = self._db()
        c.execute("INSERT INTO sync_devices(id,name,token_hash,scopes,revoked,created) VALUES(?,?,?,?,0,?)",
                  (device_id, name or "unnamed-device", _hash(token),
                   "heartbeat,poll,result", time.time()))
        c.commit(); c.close()
        # Token returned ONCE. Only the hash is stored.
        return {"device_id": device_id, "device_token": token, "name": name,
                "scopes": ["heartbeat", "poll", "result"]}

    def revoke_device(self, device_id):
        c = self._db()
        n = c.execute("UPDATE sync_devices SET revoked=1 WHERE id=?", (device_id,)).rowcount
        c.commit(); c.close()
        return n > 0

    def heartbeat(self, device_id):
        c = self._db()
        c.execute("UPDATE sync_devices SET last_heartbeat=? WHERE id=?", (time.time(), device_id))
        c.commit(); c.close()
        return {"ok": True, "server_time": time.time()}

    # --- jobs ---
    def submit_job(self, payload, priority=2):
        key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with self.lock:
            c = self._db()
            row = c.execute("SELECT id,status FROM lookup_jobs WHERE dedupe=?", (key,)).fetchone()
            if row:
                c.close()
                return {"id": row["id"], "status": row["status"], "duplicate": True}
            jid = "job-" + uuid.uuid4().hex[:12]; now = time.time()
            c.execute("INSERT INTO lookup_jobs(id,dedupe,priority,status,payload,created,updated) "
                      "VALUES(?,?,?,?,?,?,?)", (jid, key, priority, "pending",
                                                 json.dumps(payload), now, now))
            c.commit(); c.close()
            return {"id": jid, "status": "pending", "duplicate": False}

    def poll(self, device_id, limit=5):
        """Claim up to `limit` pending jobs for this device (priority order)."""
        with self.lock:
            c = self._db(); now = time.time()
            rows = c.execute("SELECT * FROM lookup_jobs WHERE status='pending' "
                             "ORDER BY priority ASC, created ASC LIMIT ?", (limit,)).fetchall()
            jobs = []
            for r in rows:
                c.execute("UPDATE lookup_jobs SET status='running',claimed_by=?,updated=? WHERE id=?",
                          (device_id, now, r["id"]))
                jobs.append({"id": r["id"], "priority": r["priority"],
                             "payload": json.loads(r["payload"])})
            c.commit(); c.close()
            return jobs

    def post_result(self, device_id, job_id, result):
        with self.lock:
            c = self._db()
            row = c.execute("SELECT * FROM lookup_jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                c.close(); return (404, {"error": "job not found"})
            if row["claimed_by"] != device_id:
                c.close(); return (403, {"error": "job not claimed by this device"})
            if row["status"] == "done":
                c.close(); return (200, {"ok": True, "duplicate": True})
            c.execute("INSERT OR REPLACE INTO lookup_results(job_id,device_id,result,created) VALUES(?,?,?,?)",
                      (job_id, device_id, json.dumps(result), time.time()))
            c.execute("UPDATE lookup_jobs SET status='done',updated=? WHERE id=?", (time.time(), job_id))
            c.commit(); c.close()
            return (200, {"ok": True, "duplicate": False})

    def stats(self):
        c = self._db()
        counts = {r["status"]: r["n"] for r in
                  c.execute("SELECT status,COUNT(*) n FROM lookup_jobs GROUP BY status")}
        devices = [dict(r) for r in c.execute(
            "SELECT id,name,scopes,revoked,created,last_heartbeat FROM sync_devices")]
        results = c.execute("SELECT COUNT(*) n FROM lookup_results").fetchone()["n"]
        c.close()
        return {"version": VERSION, "counts": counts, "devices": devices, "results": results}


def make_handler(queue):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send_json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers(); self.wfile.write(b)

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                return json.loads(raw or b"{}")
            except Exception:
                return {}

        def admin_ok(self):
            return queue.check_admin(self.headers.get("X-Admin-Key", ""))

        def device(self):
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            return queue.auth_device(token)

        def do_GET(self):
            u = urlparse(self.path); p = u.path
            if p == "/api/health":
                return self.send_json({"ok": True, "version": VERSION,
                                       "mode": "isolated test queue (simulated cloud)"})
            if p == "/api/stats":
                if not self.admin_ok():
                    return self.send_json({"error": "admin key required"}, 401)
                return self.send_json(queue.stats())
            if p == "/api/jobs/poll":
                dev = self.device()
                if not dev:
                    return self.send_json({"error": "device token required or revoked"}, 401)
                limit = int(parse_qs(u.query).get("limit", ["5"])[0])
                return self.send_json({"jobs": queue.poll(dev["id"], max(1, min(limit, 50)))})
            return self.send_json({"error": "not found"}, 404)

        def do_POST(self):
            p = urlparse(self.path).path
            data = self.body()
            if p == "/api/devices/register":
                if not self.admin_ok():
                    return self.send_json({"error": "admin key required"}, 401)
                return self.send_json(queue.register_device(data.get("name", "")), 201)
            if p == "/api/devices/revoke":
                if not self.admin_ok():
                    return self.send_json({"error": "admin key required"}, 401)
                ok = queue.revoke_device(data.get("device_id", ""))
                return self.send_json({"ok": ok}, 200 if ok else 404)
            if p == "/api/jobs":
                if not self.admin_ok():
                    return self.send_json({"error": "admin key required"}, 401)
                return self.send_json(queue.submit_job(data.get("payload", data),
                                                       int(data.get("priority", 2))), 201)
            if p == "/api/heartbeat":
                dev = self.device()
                if not dev:
                    return self.send_json({"error": "device token required or revoked"}, 401)
                return self.send_json(queue.heartbeat(dev["id"]))
            if p.startswith("/api/jobs/") and p.endswith("/result"):
                dev = self.device()
                if not dev:
                    return self.send_json({"error": "device token required or revoked"}, 401)
                job_id = p.split("/")[3]
                code, obj = queue.post_result(dev["id"], job_id, data.get("result", data))
                return self.send_json(obj, code)
            return self.send_json({"error": "not found"}, 404)

    return H


def make_server(port, db_path=None, admin_key=None, host="127.0.0.1"):
    queue = TestQueue(db_path or os.environ.get("SYNC_OS_TEST_DB", DEFAULT_DB),
                      admin_key if admin_key is not None
                      else os.environ.get("SYNC_OS_TEST_ADMIN_KEY", ""))
    server = ThreadingHTTPServer((host, port), make_handler(queue))
    cert, key = os.environ.get("SYNC_OS_TLS_CERT"), os.environ.get("SYNC_OS_TLS_KEY")
    if cert and key:  # HTTPS-ready: direct TLS when certs are provided
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.queue = queue
    return server


def main():
    port = int(os.environ.get("SYNC_OS_TEST_PORT", "8766"))
    if not os.environ.get("SYNC_OS_TEST_ADMIN_KEY"):
        print("WARNING: SYNC_OS_TEST_ADMIN_KEY not set - registration/submit disabled.")
        print('Set it first, e.g. (PowerShell):  $env:SYNC_OS_TEST_ADMIN_KEY="pick-a-long-random-key"')
    server = make_server(port)
    scheme = "https" if os.environ.get("SYNC_OS_TLS_CERT") else "http"
    print(f"CardFlow Sync OS {VERSION} ISOLATED TEST queue: {scheme}://localhost:{port}")
    print("Simulated cloud only. Not production CardFlow. Ctrl+C to stop.")
    server.serve_forever()


if __name__ == "__main__":
    main()
