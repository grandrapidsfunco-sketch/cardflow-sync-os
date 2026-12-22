#!/usr/bin/env python3
"""CardFlow Sync OS V0.5.17 Alpha - live CardFlow connection.

Local dashboard + SQLite job queue PLUS a device client. Default mode is
LIVE: pair once with a code from CardFlow More/Admin settings (start_all.py
asks for it), then heartbeat/poll/result against
https://cardflow-beta-production.up.railway.app/api/sync-os/* with the saved
device token (cardflow_live.py). Isolated test mode (test_server.py) stays
available via start_all.py --test / SYNC_OS_MODE=test and never touches live
CardFlow. Live results never contain simulated demo data.

No scraping. Stdlib only. Device token lives in a gitignored config file
(sync_os_live_config.json live / sync_os_config.json test) or env vars.
It is never shown on the dashboard.
"""
import json, os, sqlite3, threading, time, urllib.request, urllib.error, uuid, hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import cardflow_live
import updater

VERSION = "0.5.17 Alpha"
BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("SYNC_OS_DB", os.path.join(BASE, "sync_os.db"))
CONFIG_PATH = os.environ.get("SYNC_OS_CONFIG", os.path.join(BASE, "sync_os_config.json"))
PORT = int(os.environ.get("SYNC_OS_PORT", "8765"))
STARTED = time.time()

SIM_CATALOG = {
    ("pokemon", "pikachu", "049/198"): {"name": "Pikachu", "set": "Scarlet & Violet", "number": "049/198", "market_price": 0.25, "confidence": 0.98},
    ("magic", "lightning bolt", "146"): {"name": "Lightning Bolt", "set": "Magic 2010", "number": "146", "market_price": 1.25, "confidence": 0.97},
    ("yu-gi-oh", "dark magician", "CT13-EN003"): {"name": "Dark Magician", "set": "2013 Collectors Tins", "number": "CT13-EN003", "market_price": 2.50, "confidence": 0.95},
}

# --- connection state (plain words for dashboard) ---
CONN = {"status": "Not connected yet", "last_sync": None,
        "device_name": None, "device_id": None, "server": None, "remote_done": 0,
        "mode": None, "owner": None}


def load_config():
    cfg = {}
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH) as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
    # Env vars override the config file.
    cfg["server_url"] = os.environ.get("SYNC_OS_SERVER_URL", cfg.get("server_url", ""))
    cfg["device_id"] = os.environ.get("SYNC_OS_DEVICE_ID", cfg.get("device_id", ""))
    cfg["device_token"] = os.environ.get("SYNC_OS_DEVICE_TOKEN", cfg.get("device_token", ""))
    cfg["device_name"] = os.environ.get("SYNC_OS_DEVICE_NAME", cfg.get("device_name", ""))
    if not cfg["device_token"]:
        cfg["device_token"] = cfg.get("token", "")  # live pair response name
    cfg["mode"] = os.environ.get("SYNC_OS_MODE", cfg.get("mode", "")) or (
        "live" if "cardflow-beta" in str(cfg["server_url"]) else
        "test" if cfg["server_url"] else "")
    cfg["owner"] = cfg.get("owner", "")
    return cfg


_DB_INIT = set()
import threading as _threading
_DB_LOCK = _threading.Lock()

def db():
    # busy_timeout FIRST, schema init once per path under a lock:
    # 16 parallel lookups opening fresh connections must not collide
    # on journal_mode/CREATE TABLE (database is locked).
    c = sqlite3.connect(DB_PATH, timeout=30); c.row_factory = sqlite3.Row
    c.execute('PRAGMA busy_timeout=30000')
    if DB_PATH not in _DB_INIT:
        with _DB_LOCK:
            if DB_PATH not in _DB_INIT:
                c.execute('PRAGMA journal_mode=WAL')
                c.execute("""CREATE TABLE IF NOT EXISTS jobs(
                  id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, priority INTEGER, status TEXT,
                  payload TEXT, result TEXT, attempts INTEGER DEFAULT 0, next_try REAL DEFAULT 0,
                  created REAL, updated REAL, error TEXT, remote_id TEXT)""")
                cols = [r[1] for r in c.execute("PRAGMA table_info(jobs)")]
                if "remote_id" not in cols:  # Phase 1 database upgrade
                    c.execute("ALTER TABLE jobs ADD COLUMN remote_id TEXT")
                c.execute("""CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, level TEXT, msg TEXT)""")
                c.execute("""CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT)""")
                c.commit(); _DB_INIT.add(DB_PATH)
    return c


def log(level, msg):
    c = db(); c.execute("INSERT INTO log(ts,level,msg) VALUES(?,?,?)", (time.time(), level, msg))
    c.commit(); c.close()


def get_state():
    c = db(); rows = dict(c.execute("SELECT k,v FROM state").fetchall()); c.close()
    return rows.get("mode", "running")


def set_state(mode):
    c = db(); c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('mode',?)", (mode,))
    c.commit(); c.close(); log("info", f"Processing {mode}")


def _payload_cards(payload):
    try:
        p=json.loads(payload) if isinstance(payload,str) else (payload or {})
    except Exception:
        return 1
    if p.get("kind")=="set":
        return len(p.get("cards") or [])
    return 1

def _cards_in(c,statuses):
    q="SELECT payload FROM jobs WHERE status IN (%s)"%",".join("?"*len(statuses))
    return sum(_payload_cards(r["payload"]) for r in c.execute(q,statuses))

def job_counters(c):
    """Jobs + cards, persisted. Cards processed is a running total in
    the state table (seeded once from done jobs) so it survives
    restarts and never resets when the dashboard reloads."""
    counts={r["status"]:r["n"] for r in c.execute(
        "SELECT status,COUNT(*) n FROM jobs GROUP BY status")}
    row=c.execute("SELECT v FROM state WHERE k='cards_processed'").fetchone()
    if row is None:
        processed=_cards_in(c,("done",))
        c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('cards_processed',?)",
                  (str(processed),));c.commit()
    else:
        processed=int(row["v"] or 0)
    return {"jobs_waiting":counts.get("pending",0)+counts.get("running",0),
            "jobs_done":counts.get("done",0),
            "jobs_failed":counts.get("failed",0),
            "cards_waiting":_cards_in(c,("pending","running")),
            "cards_processed":processed}

def _mark_done(c,local_id,result):
    """Mark done once; add its cards to the persisted total."""
    row=c.execute("SELECT status,payload FROM jobs WHERE id=?",(local_id,)).fetchone()
    if not row or row["status"]=="done":
        return
    c.execute("UPDATE jobs SET status='done',result=?,updated=? WHERE id=?",
              (json.dumps(result),time.time(),local_id))
    n=_payload_cards(row["payload"])
    cur=c.execute("SELECT v FROM state WHERE k='cards_processed'").fetchone()
    base=int(cur["v"]) if cur else _cards_in(c,("done",))-n
    c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('cards_processed',?)",
              (str(base+n),))

def recover():
    c = db(); n = c.execute("UPDATE jobs SET status='pending' WHERE status='running'").rowcount
    c.commit(); c.close()
    if n: log("warn", f"Recovered {n} interrupted job(s) -> pending")
    return n


def submit(payload, priority=2, remote_id=None, status='pending'):
    key_src = {"remote_id": remote_id} if remote_id else payload
    key = hashlib.sha256(json.dumps(key_src, sort_keys=True).encode()).hexdigest()
    c = db()
    row = c.execute("SELECT id,status FROM jobs WHERE dedupe=?", (key,)).fetchone()
    if row:
        c.close(); return {"id": row["id"], "status": row["status"], "duplicate": True}
    jid = str(uuid.uuid4())[:8]; now = time.time()
    c.execute("INSERT INTO jobs(id,dedupe,priority,status,payload,created,updated,remote_id) VALUES(?,?,?,?,?,?,?,?)",
              (jid, key, priority, status, json.dumps(payload), now, now, remote_id))
    c.commit(); c.close()
    log("info", f"Job {jid} queued priority={priority} {payload.get('name','?')}"
                + (f" (from test server {remote_id})" if remote_id else ""))
    return {"id": jid, "status": status, "duplicate": False}


def lookup(payload, allow_simulated=True):
    """General research engine (research/): interchangeable source modules,
    cache-first, exact-printing verification, conflicts flagged, manual
    review when no permitted source answers. Scryfall (Magic) is the first
    TCGCSV feed PRIMARY identity+price enabled for all top-ten games
    (Pokemon, Magic, Yu-Gi-Oh, One Piece, Lorcana, Digimon, Weiss Schwarz,
    Flesh and Blood, Star Wars Unlimited, Dragon Ball) with identical
    rules; extra gap-fill sources are disabled stubs pending terms checks.
    Simulated demo data is a
    labeled fallback in TEST mode only -- live jobs never get it
    (allow_simulated=False). Never invents anything."""
    from research import default_engine
    import pricing
    result = default_engine(DB_PATH).research(payload)
    price = pricing.lookup_price(payload, DB_PATH)
    if result.get("found"):
        result = {**result, "pricing": price}
        if price.get("found"):
            result["market_price"] = price["market_price"]
        return result
    k = (str(payload.get("game", "")).lower(), str(payload.get("name", "")).lower(),
         str(payload.get("number", "")))
    hit = SIM_CATALOG.get(k)
    if allow_simulated and hit and str(payload.get("game", "")).strip().lower() not in ("magic", "magic: the gathering", "mtg"):
        out = {"found": True, "simulated": True, **hit,
                "source": "Simulated catalog (not a real source yet)",
                "manual_review": True,
                "note": "Simulated demo match only. " + result.get("note", ""),
                "collected_at": time.time(), "pricing": price}
        if price.get("found"):  # real price replaces simulated demo price
            out["market_price"] = price["market_price"]
        else:
            out.pop("market_price", None)
        return out
    return {**result, "pricing": price}


def process_one():
    if get_state() != "running": return False
    c = db(); now = time.time()
    row = c.execute("""SELECT * FROM jobs WHERE status='pending' AND next_try<=?
                     ORDER BY priority ASC, created ASC LIMIT 1""", (now,)).fetchone()
    if not row: c.close(); return False
    c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?", (now, row["id"])); c.commit()
    payload = json.loads(row["payload"]); attempts = row["attempts"]
    if payload.get("kind")=="set":
        # Live set jobs belong to the poll client; a recovered one was
        # interrupted and CardFlow requeues it server-side. Never run
        # it here as a single card (that wedged the worker).
        c.execute("UPDATE jobs SET status='failed',error=?,updated=? WHERE id=?",
                  ("Interrupted set job; CardFlow will requeue it",time.time(),row["id"]))
        c.commit(); c.close(); return True
    try:
        if payload.get("simulate_fail") and attempts < int(payload.get("fail_times", 1)):
            raise RuntimeError("Simulated temporary failure")
        result = lookup(payload)
        _mark_done(c,row["id"],result); c.commit()
        log("info", f"Job {row['id']} done - " + (f"{result.get('found_count',0)} found, {result.get('manual_count',0)} need a human check" if result.get("kind")=="set" else ("found" if result.get("found") else "needs a human check")))
    except Exception as e:
        attempts += 1; backoff = min(60, 2 ** attempts)
        status = "pending" if attempts < 4 else "failed"
        c.execute("UPDATE jobs SET status=?,attempts=?,next_try=?,error=?,updated=? WHERE id=?",
                  (status, attempts, time.time() + (backoff if status == "pending" else 0),
                   str(e), time.time(), row["id"])); c.commit()
        log("error", f"Job {row['id']} attempt {attempts} failed: {e} -> {status} backoff={backoff}s")
    c.close(); return True


def worker():
    while True:
        try:
            if not process_one(): time.sleep(0.5)
        except Exception as e:
            log("error", f"Worker error: {e}"); time.sleep(1)


# --- device client: live CardFlow (default) or isolated test server ---
def _request(server, path, token, method="GET", data=None, timeout=30):
    req = urllib.request.Request(server.rstrip("/") + path, method=method)
    req.add_header("User-Agent", "CardFlowSyncOS/0.5.17 (Grand Rapids Fun Co.)")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=body, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _finish_local(local_id, result):
    c = db(); _mark_done(c,local_id,result); c.commit(); c.close()


CLAIM = 100         # max jobs claimed per cycle
CLAIM_CARDS = 2000  # card budget per poll: multiple set jobs up to ~1000 cards
WORKERS = 24
CHUNK_TIMEOUT = float(os.environ.get("SYNC_OS_CHUNK_TIMEOUT","120"))  # watchdog per poll chunk        # parallel lookups; external fetches still serialize
                    # behind the 100ms-gap source locks in pricing/catalog

def _lookup_card(c):
    r = lookup(c, allow_simulated=False)
    for k in ("game","name","set_code","set_name","group_id","number","finish"):
        if c.get(k) is not None: r.setdefault(k, c[k])
    return r

def _set_result(payload,results):
    found = sum(1 for r in results if r.get("found") and not r.get("manual_review"))
    return {"kind":"set","found":found>0,"cards":results,
              "found_count":found,"manual_count":len(results)-found,
              "game":payload.get("game"),"set_name":payload.get("set_name")}

def _lookup_jobs(jobs):
    """Flatten every job's cards into ONE parallel pool. Nested pools
    (16 jobs x 16 cards) thrashed the feed locks and slowed set jobs
    below the old per-card rate (285/min, 2026-12-22)."""
    from concurrent.futures import ThreadPoolExecutor
    tasks=[];meta=[]
    for job in jobs:
        payload=job.get("payload") or {}
        local=submit(payload,job.get("priority",2),remote_id=str(job["id"]),status="running")
        if payload.get("kind")=="set":
            cards=payload.get("cards") or []
            meta.append((job,local["id"],len(tasks),len(cards)))
            tasks.extend(cards)
        else:
            meta.append((job,local["id"],len(tasks),1));tasks.append(payload)
    # Watchdog: one hung lookup (slow-drip socket, DNS, DB lock) must
    # never freeze the whole 1000-card chunk with no activity for
    # minutes (2026-12-22 stall). Daemon threads (a ThreadPoolExecutor
    # would block process exit/restart on a hung lookup), per-card
    # deadline; stuck cards come back manual-review, chunk moves on.
    # Progress logged so dashboard Activity always shows life.
    import queue as _queue
    results=[None]*len(tasks)
    if tasks:
        work=_queue.Queue(); finished_q=_queue.Queue()
        for i,t in enumerate(tasks): work.put((i,t))
        def _run():
            while True:
                try: i,t=work.get_nowait()
                except _queue.Empty: return
                try: finished_q.put((i,_lookup_card(t)))
                except Exception as e:
                    finished_q.put((i,{"found":False,"manual_review":True,
                        "note":f"Lookup failed ({e}); flagged, will retry."}))
        for _ in range(min(WORKERS,len(tasks))):
            threading.Thread(target=_run,daemon=True).start()
        done_n=0; last_log=time.time(); deadline=time.time()+CHUNK_TIMEOUT
        while done_n<len(tasks):
            try:
                i,r=finished_q.get(timeout=min(5,max(0.1,deadline-time.time())))
                results[i]=r; done_n+=1
            except _queue.Empty:
                pass
            if done_n<len(tasks) and time.time()-last_log>=5:
                log("info",f"Working: {done_n}/{len(tasks)} cards checked")
                last_log=time.time()
            if done_n<len(tasks) and time.time()>=deadline:
                stuck=len(tasks)-done_n
                log("warn",f"Watchdog: {stuck} card lookup(s) stuck "
                           f">{CHUNK_TIMEOUT}s - flagging them and moving on")
                for i in range(len(tasks)):
                    if results[i] is None:
                        results[i]={"found":False,"manual_review":True,
                            "note":"Lookup timed out on this computer; "
                                   "flagged for human check, will retry."}
                break
    done=[]
    for job,local_id,start,n in meta:
        payload=job.get("payload") or {}
        if payload.get("kind")=="set":
            done.append((local_id,{"job_id":job["id"],"result":_set_result(payload,results[start:start+n])}))
        else:
            r=results[start]
            for k in ("game","name","set","set_code","number","finish","condition","requested"):
                if payload.get(k) is not None:r.setdefault(k,payload[k])
            done.append((local_id,{"job_id":job["id"],"result":r}))
    return done

def _lookup_job(job):
    payload = job.get("payload") or {}
    local = submit(payload, job.get("priority", 2), remote_id=str(job["id"]), status="running")
    if payload.get("kind") == "set":
        results=[_lookup_card(c) for c in payload.get("cards") or []]
        return local["id"], {"job_id": job["id"], "result": _set_result(payload,results)}
    result = lookup(payload, allow_simulated=False)  # never demo data live
    for k in ("game", "name", "set", "set_code", "number", "finish",
              "condition", "requested"):
        if payload.get(k) is not None:
            result.setdefault(k, payload[k])
    return local["id"], {"job_id": job["id"], "result": result}

def _poll_live(cfg, server, token):
    """Claim up to 100 jobs, look them up 16 at a time, send all results
    back in ONE bulk request. Feed data is cached locally; any external
    fetch still goes through the 100ms-gap source locks."""
    from concurrent.futures import ThreadPoolExecutor
    _request(server, "/api/sync-os/heartbeat", token, "POST", {})
    got = _request(server, "/api/sync-os/poll", token, "POST", {"limit": CLAIM, "cards": CLAIM_CARDS})
    queue = got.get("jobs") or ([got["job"]] if got.get("job") else [])
    seen, jobs = set(), []
    for job in queue[:CLAIM]:
        if job.get("id") in seen: continue
        seen.add(job.get("id")); jobs.append(job)
    handled = 0
    if jobs:
        CONN["status"] = f"Connected to live CardFlow - working on {len(jobs)} jobs"
        _cards=sum(len((j.get("payload") or {}).get("cards") or []) or 1 for j in jobs)
        log("info", f"Working on {len(jobs)} jobs ({_cards} cards) from CardFlow")
        done = _lookup_jobs(jobs)
        # Send results in chunks of ~250 cards so a 1000-card poll
        # never exceeds the server request-size limit. Ack is fast
        # (background apply); NEVER one-by-one on a timeout.
        chunks=[];cur=[];cur_cards=0
        for _,r in done:
            n=len((r["result"].get("cards") or [])) or 1
            if cur and cur_cards+n>500:chunks.append(cur);cur=[];cur_cards=0
            cur.append(r);cur_cards+=n
        if cur:chunks.append(cur)
        for ci,chunk in enumerate(chunks):
            log("info",f"Sending results {ci+1}/{len(chunks)} back to CardFlow")
            try:
                _request(server, "/api/sync-os/result", token, "POST",
                         {"results": chunk}, timeout=45)
            except urllib.error.HTTPError as e:
                if e.code not in (400, 404, 405):
                    raise
                for r in chunk:  # older server without bulk: one by one
                    _request(server, "/api/sync-os/result", token, "POST", r, timeout=60)
        c = db()
        for local_id, r in done:
            _mark_done(c,local_id,r["result"])
        c.commit(); c.close()
        handled = sum(len((r["result"].get("cards") or [])) or 1 for _, r in done)
    CONN.update(status="Connected to live CardFlow", mode="live",
                last_sync=time.time(),
                device_name=cfg.get("device_name") or None,
                device_id=cfg.get("device_id") or None, server=server,
                owner=cfg.get("owner") or None)
    CONN["remote_done"] += handled
    if handled:
        log("info", f"Live CardFlow: {handled} job(s) done, results sent back")
    return handled


def _poll_test(cfg, server, token):
    """Isolated test server contract (unchanged Phase 2 endpoints)."""
    _request(server, "/api/heartbeat", token, "POST", {})
    got = _request(server, "/api/jobs/poll?limit=5", token)
    handled = 0
    for job in got.get("jobs", []):
        local = submit(job["payload"], job.get("priority", 2), remote_id=job["id"])
        result = lookup(job["payload"])
        _request(server, f"/api/jobs/{job['id']}/result", token, "POST", {"result": result})
        _finish_local(local["id"], result)
        handled += 1
    CONN.update(status="Connected to isolated test server", mode="test",
                last_sync=time.time(),
                device_name=cfg.get("device_name") or None,
                device_id=cfg.get("device_id") or None, server=server)
    CONN["remote_done"] += handled
    if handled:
        log("info", f"Test server: {handled} job(s) done, results sent back")
    return handled


def poll_once(cfg=None):
    """One heartbeat + poll + process + result roundtrip. Returns jobs handled.
    Raises on connection/auth failure so callers can show it plainly."""
    cfg = cfg or load_config()
    server = cfg.get("server_url", "")
    token = cfg.get("device_token") or cfg.get("token", "")
    if not server or not token:
        CONN["status"] = ("Not connected yet - double-click "
                          "START-CARDFLOW-SYNC-OS.bat and type the pairing "
                          "code from CardFlow More/Admin settings")
        return 0
    mode = cfg.get("mode") or ("live" if "cardflow-beta" in server else "test")
    if mode == "live":
        return _poll_live(cfg, server, token)
    return _poll_test(cfg, server, token)


def cycle_wait(handled):
    # Full chunk -> next chunk immediately, continuous until queue empty.
    # Partial chunk -> 1s (refill may add more). Empty -> idle poll.
    if handled > 0: return 0  # V0.5.17 any work -> next chunk immediately  # full-ish chunk: next poll immediately
    if handled > 0: return 1
    return 0.5  # V0.5.17 empty queue: refill is immediate server-side, poll again fast

def client_loop(max_cycles=None):
    wait = float(os.environ.get("SYNC_OS_POLL_SECONDS", "5"))
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        cycles += 1
        cfg = load_config()
        if cfg.get("server_url") and (cfg.get("device_token") or cfg.get("token")):
            live = cfg.get("mode") == "live"
            where = "Live CardFlow" if live else "Test server"
            try:
                handled = poll_once(cfg); wait = cycle_wait(handled)
            except urllib.error.HTTPError as e:
                if e.code == 503 and live:
                    CONN["status"] = ("CardFlow Sync OS tables are not set up "
                                      "yet on the server (503) - will keep "
                                      "trying; tell Steve")
                elif e.code == 401 and live:
                    CONN["status"] = ("Live sign-in rejected - run START again "
                                      "and type a new pairing code from "
                                      "CardFlow More/Admin settings")
                elif e.code == 401:
                    CONN["status"] = "Device token rejected (revoked?) - register again"
                else:
                    CONN["status"] = f"{where} error {e.code} - will keep trying"
                log("error", f"Poll failed: HTTP {e.code}")
            except Exception as e:
                slow = "timed out" in str(e).lower()
                CONN["status"] = (f"{where} was slow to answer - "
                                  "will try again automatically" if slow
                                  else f"{where} unreachable - will keep trying")
                log("error", "CardFlow was slow to answer - retrying "
                    "automatically, nothing lost" if slow
                    else f"Could not reach CardFlow ({e}) - retrying automatically")
                wait = min(60, max(wait, 2) * 2)  # back off (never 0*2 busy-loop)
        if max_cycles is None or cycles < max_cycles: time.sleep(wait)


CATALOG_CACHE={"at":0,"data":None,"running":False}
CATALOG_FILE=os.environ.get("SYNC_OS_CATALOG_CACHE",os.path.join(BASE,"sync_os_catalog_cache.json"))
def _merge_catalog(old,new):
    """Never downgrade: blank/zero/partial refresh keeps last good."""
    if not old or not old.get("games"):return new
    if not new or not new.get("games"):return old
    omap={g.get("game"):g for g in old["games"]};games=[]
    for g in new["games"]:
        o=omap.get(g.get("game"))
        if o and (o.get("cards") or 0)>0 and ((g.get("cards") or 0)==0 or g["cards"]<o["cards"]*0.98):
            games.append({**o,"stale":True})
        else:games.append(g)
    out={**new,"games":games}
    if all((g.get("cards") or 0)>0 for g in games) and all(g.get("photos") is not None for g in games):
        tot={k:sum(g.get(k) or 0 for g in games) for k in ("cards","photos","prices")}
        out["overall"]={"cards":tot["cards"],"photos":tot["photos"],"prices":tot["prices"],
          "photo_pct":round(100*tot["photos"]/tot["cards"],2),"price_pct":round(100*tot["prices"]/tot["cards"],2),
          "gaps":(tot["cards"]-tot["photos"])+(tot["cards"]-tot["prices"]),"complete":True}
    elif (old.get("overall") or {}).get("cards"):out["overall"]=old["overall"]
    for k in ("jobs_pending","jobs_done"):
        if out.get(k) is None:out[k]=old.get(k) or 0
    return out
def _save_catalog(data):
    try:
        tmp=CATALOG_FILE+".tmp"
        with open(tmp,"w") as f:json.dump(data,f)
        os.replace(tmp,CATALOG_FILE)
    except Exception:pass
def _load_catalog():
    try:
        with open(CATALOG_FILE) as f:
            d=json.load(f)
        return d if d and d.get("games") else None
    except Exception:return None
def catalog_stats():
    """Catalog totals, fetched in the background so the dashboard
    never waits on CardFlow. Returns last good data, or a plain
    'counting' note while the first fetch runs. Retries every 15s
    until CardFlow answers, then refreshes every 60s."""
    now=time.time();data=CATALOG_CACHE["data"]
    if not data:
        data=_load_catalog()
        if data:CATALOG_CACHE["data"]=data
    fresh=data and data.get("games") and now-CATALOG_CACHE["at"]<60
    if fresh or CATALOG_CACHE["running"]:return data
    if data and now-CATALOG_CACHE["at"]<15:return data
    CATALOG_CACHE["running"]=True
    def fetch():
        try:
            cfg=load_config();server=cfg.get("server_url");token=cfg.get("device_token") or cfg.get("token","")
            if server and token and "cardflow-beta" in str(server):
                got=_request(server,"/api/sync-os/stats",token,"POST",{},timeout=30)
                if got and got.get("games"):
                    merged=_merge_catalog(CATALOG_CACHE["data"],got)
                    CATALOG_CACHE.update(at=time.time(),data=merged);_save_catalog(merged);return
                if got and got.get("computing") and not (CATALOG_CACHE["data"] or {}).get("games"):
                    CATALOG_CACHE.update(at=time.time(),data={"computing":True,
                        "message":got.get("message") or "Counting catalog totals in CardFlow."});return
                CATALOG_CACHE["at"]=time.time();return
            CATALOG_CACHE["at"]=time.time()  # never blank last good
        except Exception:
            # Keep last good totals; plain note only if we have none.
            if not (CATALOG_CACHE["data"] or {}).get("games"):
                CATALOG_CACHE.update(at=time.time(),data={"computing":True,
                    "message":"CardFlow was slow to answer - retrying automatically, nothing lost. Jobs keep running."})
            else:
                CATALOG_CACHE["at"]=time.time()
        finally:
            CATALOG_CACHE["running"]=False
    threading.Thread(target=fetch,daemon=True).start()
    return data or {"computing":True,
        "message":"Counting catalog totals in CardFlow. This can take a minute the first time; jobs keep running."}

def stats():
    c = db()
    counters = job_counters(c)
    counts = {r["status"]: r["n"] for r in c.execute("SELECT status,COUNT(*) n FROM jobs GROUP BY status")}
    logs = [dict(r) for r in c.execute("SELECT ts,level,msg FROM log ORDER BY id DESC LIMIT 20")]
    jobs = [dict(r) for r in c.execute(
        "SELECT id,priority,status,payload,result,attempts,error,remote_id FROM jobs ORDER BY created DESC LIMIT 20")]
    c.close()
    try:
        import resource; ram = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        ram = None
    cfg = load_config()
    return {"version": VERSION, "mode": get_state(), "connection": CONN["status"],
            "connection_mode": CONN["mode"] or cfg.get("mode") or None,
            "owner": CONN["owner"] or cfg.get("owner") or None,
            "games": cardflow_live.GAMES, "pipeline": cardflow_live.PIPELINE,
            "pipeline_note": cardflow_live.PIPELINE_NOTE,
            "device_name": CONN["device_name"], "device_id": CONN["device_id"],
            "server": CONN["server"], "last_sync": CONN["last_sync"],
            "remote_done": CONN["remote_done"],
            "uptime_s": round(time.time() - STARTED), "counts": counts,
            "counters": counters,
            "jobs": jobs, "log": logs, "ram_mb": ram,
            "ai_usage": "$0.00 (no AI yet)", "catalog": catalog_stats()}


PAGE = """<!doctype html><html><head><meta charset=utf-8><title>CardFlow Sync OS</title>
<style>body{font-family:system-ui;background:#07182b;color:#eaf4ff;margin:0;padding:24px}
h1{color:#35b9f3}h1 b{color:#b7ef35}.card{background:#0d2742;border:1px solid #1d4a73;border-radius:14px;padding:16px;margin:12px 0}
button{background:#35b9f3;border:0;border-radius:10px;padding:10px 16px;font-weight:700;cursor:pointer;margin-right:8px}
button.alt{background:#b7ef35}small{color:#9fc3e0}
.tiles{display:flex;gap:12px;flex-wrap:wrap}.tile{background:#0d2742;border:1px solid #1d4a73;border-radius:14px;padding:16px;min-width:140px;flex:1}
.tile .n{font-size:34px;font-weight:800}.tile .l{color:#9fc3e0}
table{width:100%;border-collapse:collapse}td,th{padding:6px 8px;border-bottom:1px solid #1d4a73;text-align:left}</style></head>
<body><h1>CARD<b>FLOW</b> Sync OS</h1><p>V0.5.17 Alpha · Live CardFlow connection (pair once with the code in CardFlow More/Admin settings) · Prices: TCGCSV feed (refresh every 48h default; age shown; listing prices never auto-changed) · eBay price manual review</p>
<div class=card><button onclick="act('start')">Start</button><button onclick="act('pause')">Pause</button>
<button onclick="act('resume')">Resume</button><button onclick="act('stop')">Stop</button>
<button class=alt onclick="demo()">Add simulated jobs</button><button onclick="act('retry')">Retry failed</button></div>
<div class=card><h3>Update</h3>
<p><small>Checks GitHub for a newer Sync OS. Updating downloads it, backs up this version first, keeps your pairing and card data, and restarts by itself. No more manual ZIP downloads.</small></p>
<p>You're on <b>V0.5.17 Alpha</b>. <span id=upd_status>Not checked yet.</span></p>
<button onclick="checkUpdate()">Check for update</button>
<button class=alt id=upd_btn onclick="applyUpdate()" disabled>Update now</button></div>
<div class=card><h3>Jobs</h3>
<p><small>One job can be a whole set of cards. Jobs count the work packets; cards count every card inside them. Totals are saved on this computer and keep counting across restarts.</small></p>
<div class=tiles>
<div class=tile><div class=n id=pending>–</div><div class=l>Jobs waiting</div></div>
<div class=tile><div class=n id=done>–</div><div class=l>Jobs done</div></div>
<div class=tile><div class=n id=cards_waiting>–</div><div class=l>Cards waiting (in those jobs)</div></div>
<div class=tile><div class=n id=cards_processed>–</div><div class=l>Total cards processed</div></div>
<div class=tile><div class=n id=failed>–</div><div class=l>Jobs failed</div></div>
<div class=tile><div class=n id=uptime>–</div><div class=l>Running (minutes)</div></div>
</div></div>
<div class=card><div id=conn>Checking connection…</div><small id=sync></small></div>
<div class=card><h3>Catalog data (from CardFlow)</h3><div id=catalog>Loading catalog…</div></div>
<div class=card><h3>Games we cover (top ten) &amp; settings</h3>
<p><small>All ten games use the same rules. The TCG feed is on for card info and price for every game. Extra backup sources stay off until their rules are checked; that does not change the main rules. Only exception: Yu-Gi-Oh searches by card number first.</small></p>
<table><thead><tr><th>Game</th><th>Catalog</th><th>Pricing</th></tr></thead><tbody>
__GAME_ROWS__
</tbody></table></div>
<div class=card><h3>Recent jobs</h3><table><thead><tr><th>Card</th><th>Status</th><th>Result</th></tr></thead>
<tbody id=jobs></tbody></table></div>
<div class=card><h3>Activity</h3><div id=log></div></div>
<script>
async function act(a){await fetch('/api/'+a,{method:'POST'});load()}
async function demo(){await fetch('/api/demo',{method:'POST'});load()}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
async function load(){let d=await (await fetch('/api/stats')).json();
let ct=d.counters||{};pending.textContent=(ct.jobs_waiting??((d.counts.pending||0)+(d.counts.running||0))).toLocaleString();done.textContent=(ct.jobs_done??d.counts.done??0).toLocaleString();failed.textContent=(ct.jobs_failed??d.counts.failed??0).toLocaleString();cards_waiting.textContent=(ct.cards_waiting??0).toLocaleString();cards_processed.textContent=(ct.cards_processed??0).toLocaleString();
uptime.textContent=Math.floor(d.uptime_s/60);
conn.innerHTML='<b>'+esc(d.connection)+'</b>'+(d.device_name?' · Device: '+esc(d.device_name):'')
 +(d.mode!=='running'?' · Processing '+esc(d.mode):'');
sync.textContent=d.last_sync?('Last sync: '+new Date(d.last_sync*1000).toLocaleTimeString()
 +' · Jobs from '+(d.connection_mode==='live'?'live CardFlow':'test server')+' done: '+d.remote_done):'No sync yet. Double-click START-CARDFLOW-SYNC-OS.bat and type the pairing code from CardFlow More/Admin settings.';
jobs.innerHTML=d.jobs.map(j=>{let p={},r={};try{p=JSON.parse(j.payload)}catch(e){}try{r=JSON.parse(j.result||'{}')}catch(e){}
let label=p.kind==='set'?('Set: '+esc(p.set_name||p.game||'set')+' ('+((p.cards||[]).length)+' cards)'):(esc(p.name||'?')+' '+esc(p.number||''));return '<tr><td>'+label+'</td><td>'+esc(j.status)+'</td><td>'
+(j.status==='done'?(r.kind==='set'?('Set done · '+r.found_count+' found · '+r.manual_count+' need a human check'):(r.found?('Found · '+esc(r.set||'')+' #'+esc(r.number||'')+(r.pricing&&r.pricing.found?(' · Market $'+Number(r.pricing.market_price).toFixed(2)+' ('+esc(r.pricing.source)+(r.pricing.price_age?', '+esc(r.pricing.price_age):'')+(r.pricing.stale?', STALE - last known price kept':'')+')'):(r.pricing?' · Price: manual review':''))+(r.original_image_url?' · image ref saved':' · image: '+(r.image_status||'missing'))+(r.simulated?' · simulated':' · '+esc(r.source||'verified'))):'Needs a human check - could not verify this exact card yet')):esc(j.error||''))+'</td></tr>'}).join('')
||'<tr><td colspan=3>No jobs yet</td></tr>';
let cat=d.catalog;
if(cat&&cat.games){let ch=(g,k,u)=>g.change?(' <small>('+(g.change[k]>=0?'+':'')+g.change[k]+u+' vs yesterday)</small>'):'';
let row=g=>g.cards==null?'<tr><td>'+esc(g.game)+'</td><td colspan=4>Counting…</td></tr>':'<tr><td>'+esc(g.game)+(g.stale?' <small>(last count)</small>':'')+'</td><td>'+g.cards.toLocaleString()+ch(g,'cards','')+'</td><td>'+g.photo_pct+'%'+ch(g,'photo_pct','%')+'</td><td>'+g.price_pct+'%'+ch(g,'price_pct','%')+'</td><td>'+g.gaps.toLocaleString()+ch(g,'gaps','')+'</td></tr>';
catalog.innerHTML='<p>Jobs on CardFlow: <b>'+cat.jobs_pending+'</b> waiting · <b>'+cat.jobs_done+'</b> done · Price refresh every '+cat.refresh_hours+' hours · Next daily missing check: '+esc((cat.next_daily_recheck||'').slice(0,16).replace('T',' '))+' UTC · Next price refresh: '+esc((cat.next_price_refresh||'manual').slice(0,16).replace('T',' '))+(cat.next_price_refresh?' UTC':'')+'</p>'
+'<table><thead><tr><th>Game</th><th>Total cards</th><th>With photo</th><th>With price</th><th>Gaps left</th></tr></thead><tbody>'
+cat.games.map(row).join('')+row({...cat.overall,game:'All games'})+'</tbody></table>'
+(cat.yesterday?'<small>Change is vs yesterday ('+esc(cat.yesterday.date)+').</small>':'<small>First snapshot saved today — yesterday-vs-today starts tomorrow.</small>')}
else if(!catalog.querySelector('table'))catalog.textContent=(cat&&cat.message)?cat.message:'Catalog data not available yet (connect to live CardFlow first).';
log.innerHTML=d.log.map(l=>'<div><small>'+new Date(l.ts*1000).toLocaleTimeString()+'</small> '+esc(l.msg)+'</div>').join('')}

async function checkUpdate(){upd_status.textContent='Checking GitHub…';try{let d=await (await fetch('/api/update/check')).json();
if(d.error){upd_status.textContent='Check failed: '+d.error;return}
upd_status.textContent=d.update_available?('Update available: V'+d.latest+' Alpha'):'You are up to date (latest V'+d.latest+').';
upd_btn.disabled=!d.update_available}catch(e){upd_status.textContent='Check failed - are you online?'}}
async function applyUpdate(){if(!confirm('Download and install the update? Sync OS will restart by itself. Your pairing and data stay.'))return;
upd_btn.disabled=true;upd_status.textContent='Downloading and installing… dashboard will restart, give it a few seconds then refresh.';
try{let d=await (await fetch('/api/update/apply',{method:'POST'})).json();
upd_status.textContent=d.error?('Update failed, nothing changed: '+d.error):('Updated to V'+d.version+' - restarting… refresh in a few seconds.')}catch(e){upd_status.textContent='Restarting… refresh in a few seconds.'}}
checkUpdate();
load();setInterval(load,2000)</script></body></html>"""
# Dashboard game rows come from the one scope list (cardflow_live.GAMES).
PAGE = PAGE.replace("__GAME_ROWS__", "\n".join(
    f"<tr><td>{g['game']}</td><td>{g['catalog']}</td><td>{g['pricing']}</td></tr>"
    for g in cardflow_live.GAMES))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/api/stats": return self.send_json(stats())
        if p == "/api/update/check":
            try: return self.send_json(updater.check_latest())
            except Exception as e: return self.send_json({"error": str(e)})
        if p == "/api/health":
            cfg = load_config()
            return self.send_json({"ok": True, "version": VERSION,
                                   "mode": CONN["mode"] or cfg.get("mode") or None})
        b = PAGE.encode(); self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        p = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        try: data = json.loads(body or b"{}")
        except Exception: data = {}
        if p in ("/api/start", "/api/resume"): set_state("running")
        elif p == "/api/pause": set_state("paused")
        elif p == "/api/stop": set_state("stopped")
        elif p == "/api/retry":
            c = db(); c.execute("UPDATE jobs SET status='pending',attempts=0,next_try=0 WHERE status='failed'")
            c.commit(); c.close()
        elif p == "/api/jobs":
            return self.send_json(submit(data.get("payload", data), int(data.get("priority", 2))))
        elif p == "/api/update/apply":
            try:
                result = updater.download_and_apply()
            except Exception as e:
                return self.send_json({"error": str(e)})
            if not result.get("applied"):
                return self.send_json({"error": "Already up to date."})
            self.send_json(result)
            threading.Thread(target=lambda: (time.sleep(1), updater.restart()), daemon=True).start()
            return
        elif p == "/api/demo":
            out = [submit({"game": "Pokemon", "name": "Pikachu", "set_code": "SVI", "number": "049/198", "finish": "Normal", "condition": "Near Mint"}, 1),
                   submit({"game": "Magic", "name": "Lightning Bolt", "set_code": "M10", "number": "146", "finish": "nonfoil"}, 2),
                   submit({"game": "Pokemon", "name": "Unknown Card", "number": "999"}, 3),
                   submit({"game": "Pokemon", "name": "Pikachu", "set_code": "SVI", "number": "049/198", "finish": "Normal", "condition": "Near Mint"}, 1)]
            return self.send_json({"submitted": out})
        else:
            return self.send_json({"error": "not found"}, 404)
        return self.send_json({"ok": True, "mode": get_state()})


def main():
    try:
        httpd=ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        print(f"Sync OS is already running (port {PORT} in use). "
              "Close the old black window first, then START again.")
        return
    recover(); set_state("running")
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=client_loop, daemon=True).start()
    cfg = load_config()
    print(f"CardFlow Sync OS {VERSION} dashboard: http://localhost:{PORT}")
    if cfg.get("server_url") and cfg.get("device_token"):
        label = "Live CardFlow" if cfg.get("mode") == "live" else "Test server"
        print(f"{label}: {cfg['server_url']} (polling)")
    else:
        print("Not paired yet - double-click START-CARDFLOW-SYNC-OS.bat and "
              "type the pairing code from CardFlow More/Admin settings.")
    print("Ctrl+C to stop.")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
