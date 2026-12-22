#!/usr/bin/env python3
"""CardFlow Sync OS V0.1.0 Alpha - Phase 1 standalone, simulated only.
Stdlib only. Local dashboard + SQLite job queue. No production access.
"""
import json, os, sqlite3, threading, time, uuid, hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

VERSION = "0.1.0 Alpha"
DB_PATH = os.environ.get("SYNC_OS_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sync_os.db"))
PORT = int(os.environ.get("SYNC_OS_PORT", "8765"))
STARTED = time.time()

# Simulated catalog (test data only, clearly labeled)
SIM_CATALOG = {
    ("pokemon","pikachu","049/198"): {"name":"Pikachu","set":"Scarlet & Violet","number":"049/198","market_price":0.25,"confidence":0.98},
    ("magic","lightning bolt","146"): {"name":"Lightning Bolt","set":"Magic 2010","number":"146","market_price":1.25,"confidence":0.97},
    ("yu-gi-oh","dark magician","CT13-EN003"): {"name":"Dark Magician","set":"2013 Collectors Tins","number":"CT13-EN003","market_price":2.50,"confidence":0.95},
}

def db():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS jobs(
      id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, priority INTEGER, status TEXT,
      payload TEXT, result TEXT, attempts INTEGER DEFAULT 0, next_try REAL DEFAULT 0,
      created REAL, updated REAL, error TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, level TEXT, msg TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT)""")
    c.commit(); return c

def log(level, msg):
    c=db(); c.execute("INSERT INTO log(ts,level,msg) VALUES(?,?,?)",(time.time(),level,msg)); c.commit(); c.close()

def get_state():
    c=db(); rows=dict(c.execute("SELECT k,v FROM state").fetchall()); c.close()
    return rows.get("mode","running")  # running|paused|stopped

def set_state(mode):
    c=db(); c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('mode',?)",(mode,)); c.commit(); c.close()
    log("info", f"Processing {mode}")

def recover():
    """Crash recovery: running jobs from a previous crash go back to pending."""
    c=db(); n=c.execute("UPDATE jobs SET status='pending' WHERE status='running'").rowcount; c.commit(); c.close()
    if n: log("warn", f"Recovered {n} interrupted job(s) -> pending")
    return n

def submit(payload, priority=2):
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    c=db()
    row=c.execute("SELECT id,status FROM jobs WHERE dedupe=?",(key,)).fetchone()
    if row:
        c.close(); return {"id":row["id"],"status":row["status"],"duplicate":True}
    jid=str(uuid.uuid4())[:8]; now=time.time()
    c.execute("INSERT INTO jobs(id,dedupe,priority,status,payload,created,updated) VALUES(?,?,?,?,?,?,?)",
              (jid,key,priority,"pending",json.dumps(payload),now,now)); c.commit(); c.close()
    log("info", f"Job {jid} queued priority={priority} {payload.get('name','?')}")
    return {"id":jid,"status":"pending","duplicate":False}

def process_one():
    if get_state()!="running": return False
    c=db(); now=time.time()
    row=c.execute("""SELECT * FROM jobs WHERE status='pending' AND next_try<=?
                     ORDER BY priority ASC, created ASC LIMIT 1""",(now,)).fetchone()
    if not row: c.close(); return False
    c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?",(now,row["id"])); c.commit()
    payload=json.loads(row["payload"]); attempts=row["attempts"]
    try:
        if payload.get("simulate_fail") and attempts < int(payload.get("fail_times",1)):
            raise RuntimeError("Simulated temporary failure")
        k=(str(payload.get("game","")).lower(), str(payload.get("name","")).lower(), str(payload.get("number","")))
        hit=SIM_CATALOG.get(k)
        if hit:
            result={"found":True,"simulated":True,**hit,"source":"Phase 1 simulated catalog","collected_at":now}
        else:
            result={"found":False,"simulated":True,"note":"No simulated match. Price not invented.","collected_at":now}
        c.execute("UPDATE jobs SET status='done',result=?,error=NULL,updated=? WHERE id=?",
                  (json.dumps(result),time.time(),row["id"])); c.commit()
        log("info", f"Job {row['id']} done found={result['found']}")
    except Exception as e:
        attempts+=1; backoff=min(60, 2**attempts)
        status="pending" if attempts<4 else "failed"
        c.execute("UPDATE jobs SET status=?,attempts=?,next_try=?,error=?,updated=? WHERE id=?",
                  (status,attempts,time.time()+ (backoff if status=="pending" else 0),str(e),time.time(),row["id"])); c.commit()
        log("error", f"Job {row['id']} attempt {attempts} failed: {e} -> {status} backoff={backoff}s")
    c.close(); return True

def worker():
    while True:
        try:
            if not process_one(): time.sleep(0.5)
        except Exception as e:
            log("error", f"Worker error: {e}"); time.sleep(1)

def stats():
    c=db()
    counts={r["status"]:r["n"] for r in c.execute("SELECT status,COUNT(*) n FROM jobs GROUP BY status")}
    logs=[dict(r) for r in c.execute("SELECT ts,level,msg FROM log ORDER BY id DESC LIMIT 30")]
    jobs=[dict(r) for r in c.execute("SELECT id,priority,status,payload,result,attempts,error FROM jobs ORDER BY created DESC LIMIT 30")]
    c.close()
    try:
        import resource; ram=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,1)
    except Exception: ram=None
    return {"version":VERSION,"mode":get_state(),"connection":"SIMULATED (Phase 1 - not connected to CardFlow)",
            "uptime_s":round(time.time()-STARTED),"counts":counts,"jobs":jobs,"log":logs,"ram_mb":ram,
            "ai_usage":"$0.00 (no AI in Phase 1)"}

PAGE="""<!doctype html><html><head><meta charset=utf-8><title>CardFlow Sync OS</title>
<style>body{font-family:system-ui;background:#07182b;color:#eaf4ff;margin:0;padding:24px}
h1{color:#35b9f3}h1 b{color:#b7ef35}.card{background:#0d2742;border:1px solid #1d4a73;border-radius:14px;padding:16px;margin:12px 0}
button{background:#35b9f3;border:0;border-radius:10px;padding:10px 16px;font-weight:700;cursor:pointer;margin-right:8px}
button.alt{background:#b7ef35}pre{white-space:pre-wrap;word-break:break-word}small{color:#9fc3e0}</style></head>
<body><h1>CARD<b>FLOW</b> Sync OS</h1><p>V0.1.0 Alpha · Phase 1 · Simulated only — not connected to live CardFlow</p>
<div class=card><button onclick="act('start')">Start</button><button onclick="act('pause')">Pause</button>
<button onclick="act('resume')">Resume</button><button onclick="act('stop')">Stop</button>
<button class=alt onclick="demo()">Add simulated jobs</button><button onclick="act('retry')">Retry failed</button></div>
<div class=card><pre id=s>Loading…</pre></div>
<script>
async function act(a){await fetch('/api/'+a,{method:'POST'});load()}
async function demo(){await fetch('/api/demo',{method:'POST'});load()}
async function load(){let r=await fetch('/api/stats');let d=await r.json();
document.getElementById('s').textContent=JSON.stringify(d,null,2)}
load();setInterval(load,2000)</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_json(self,obj,code=200):
        b=json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p=urlparse(self.path).path
        if p=="/api/stats": return self.send_json(stats())
        if p=="/api/health": return self.send_json({"ok":True,"version":VERSION})
        b=PAGE.encode(); self.send_response(200); self.send_header("Content-Type","text/html")
        self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        p=urlparse(self.path).path
        length=int(self.headers.get("Content-Length") or 0)
        body=self.rfile.read(length) if length else b"{}"
        try: data=json.loads(body or b"{}")
        except Exception: data={}
        if p=="/api/start" or p=="/api/resume": set_state("running")
        elif p=="/api/pause": set_state("paused")
        elif p=="/api/stop": set_state("stopped")
        elif p=="/api/retry":
            c=db(); c.execute("UPDATE jobs SET status='pending',attempts=0,next_try=0 WHERE status='failed'"); c.commit(); c.close()
        elif p=="/api/jobs": return self.send_json(submit(data.get("payload",data), int(data.get("priority",2))))
        elif p=="/api/demo":
            out=[submit({"game":"Pokemon","name":"Pikachu","number":"049/198"},1),
                 submit({"game":"Magic","name":"Lightning Bolt","number":"146"},2),
                 submit({"game":"Pokemon","name":"Unknown Card","number":"999"},3),
                 submit({"game":"Pokemon","name":"Pikachu","number":"049/198"},1)]
            return self.send_json({"submitted":out})
        else: return self.send_json({"error":"not found"},404)
        return self.send_json({"ok":True,"mode":get_state()})

def main():
    recover(); set_state("running")
    threading.Thread(target=worker,daemon=True).start()
    print(f"CardFlow Sync OS {VERSION} dashboard: http://localhost:{PORT}")
    print("Phase 1 simulated only. Ctrl+C to stop.")
    ThreadingHTTPServer(("127.0.0.1",PORT),H).serve_forever()

if __name__=="__main__": main()
