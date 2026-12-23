#!/usr/bin/env python3
"""CardFlow Sync OS V0.5.25 Alpha - live CardFlow connection.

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
import json, os, random, sqlite3, threading, time, urllib.request, urllib.error, uuid, hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import cardflow_live
import dashboard_auth
import updater

VERSION = "0.5.25 Alpha"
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
        "live" if cardflow_live.is_allowed_live_url(cfg["server_url"]) else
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


def activity_log_text():
    """Complete saved Activity history as plain text, oldest first.

    The dashboard screen only shows the latest 20 lines, but every
    activity line is saved in the local database (sync_os.db), and
    dashboard updates preserve that database and any .log files.
    This export reads ALL saved rows -- nothing is trimmed -- plus
    any plain .log files sitting next to the app (e.g. the update
    restart log), so the download is the whole history on this PC.
    """
    c = db()
    rows = c.execute("SELECT ts,level,msg FROM log ORDER BY id ASC").fetchall()
    c.close()
    lines = [
        "CardFlow Sync OS - complete activity log",
        f"Version: {VERSION}",
        "Downloaded: " + time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        f"Saved activity lines: {len(rows)} (oldest first; "
        "the dashboard screen shows only the latest 20)",
        "",
    ]
    for r in rows:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"] or 0))
        lines.append(f"[{stamp}] {str(r['level'] or 'info').upper()}: {r['msg']}")
    if not rows:
        lines.append("(no saved activity yet)")
    # Plain log files next to the app (update/restart output etc.).
    # Preserved across dashboard updates; include them verbatim.
    try:
        names = sorted(n for n in os.listdir(BASE) if n.endswith(".log"))
    except Exception:
        names = []
    for name in names:
        try:
            with open(os.path.join(BASE, name), encoding="utf-8",
                      errors="replace") as f:
                body = f.read()
        except Exception:
            continue
        lines += ["", f"===== {name} =====", body.rstrip("\n")]
    return "\n".join(lines) + "\n"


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

def _job_label(payload):
    """Plain game/set label for Activity (V0.5.19: log hid identity)."""
    if not isinstance(payload,dict):return "card"
    game=payload.get("game") or "?"
    if payload.get("kind")=="set":
        return f"{game} · {payload.get('set_name') or payload.get('set_code') or 'set'} ({len(payload.get('cards') or [])} cards)"
    return f"{game} · {payload.get('set_name') or payload.get('set') or ''} · {payload.get('name') or '?'} #{payload.get('number') or ''}".strip()
def _content_key(payload):
    """Content dedupe: same game/set/cards/scan = same work, whatever
    new server job id it arrives under (repeats in Dec 22 log)."""
    if not isinstance(payload,dict):return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    def ident(c):
        return {k:str(c.get(k) or "").casefold() for k in ("game","name","set_code","set_name","group_id","number","finish")}
    if payload.get("kind")=="set":
        body={"kind":"set","game":str(payload.get("game") or "").casefold(),
              "group_id":str(payload.get("group_id") or ""),"set_name":str(payload.get("set_name") or "").casefold(),
              "scan":str(payload.get("scan") or ""),"cards":sorted(json.dumps(ident(c),sort_keys=True) for c in payload.get("cards") or [])}
    else:
        body={**ident(payload),"scan":str(payload.get("scan") or ""),"missing":sorted(payload.get("missing") or [])}
    return hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
_POLL_LOCK=threading.Lock()
_BACKOFF={"fails":0,"outage":False}
def poll_backoff(fails):
    return [5,15,30,60][min(max(fails,1)-1,3)]+random.uniform(0,1)
def _pending_chunks():
    c=db();row=c.execute("SELECT v FROM state WHERE k='pending_result_chunks'").fetchone();c.close()
    try:return json.loads(row["v"]) if row else []
    except Exception:return []
def _save_pending_chunks(chunks):
    c=db();c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('pending_result_chunks',?)",(json.dumps(chunks),));c.commit();c.close()

def _cards_in(c,statuses):
    q="SELECT payload FROM jobs WHERE status IN (%s)"%",".join("?"*len(statuses))
    return sum(_payload_cards(r["payload"]) for r in c.execute(q,statuses))

def _et_today():
    try:
        from zoneinfo import ZoneInfo
        import datetime as _dt;return _dt.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        import datetime as _dt;return (_dt.datetime.now(_dt.timezone.utc)-_dt.timedelta(hours=5)).date().isoformat()
def _today_bucket(c):
    """Cards/jobs processed today (ET), persisted; resets at local
    midnight, never touches lifetime totals."""
    today=_et_today();row=c.execute("SELECT v FROM state WHERE k='processed_today'").fetchone()
    try:td=json.loads(row["v"]) if row else {}
    except Exception:td={}
    if td.get("date")!=today:
        td={"date":today,"cards":0,"jobs":0}
        c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('processed_today',?)",(json.dumps(td),));c.commit()
    return td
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
    brow=c.execute("SELECT v FROM state WHERE k='jobs_done_baseline'").fetchone()
    baseline=int(brow["v"] or 0) if brow else 0
    td=_today_bucket(c)
    return {"cards_processed_today":td.get("cards") or 0,"jobs_done_today":td.get("jobs") or 0,
            "jobs_waiting":counts.get("pending",0)+counts.get("running",0),
            "jobs_done":counts.get("done",0)+baseline,
            "jobs_failed":counts.get("failed",0),
            "cards_waiting":_cards_in(c,("pending","running")),
            "cards_processed":processed}

def restore_totals(data):
    """V0.5.24: a fresh local folder/database must not show zero
    tiles when CardFlow already has the work done. Restore jobs-done
    baseline + cards-processed from the server totals, never
    downgrading a local total that is already higher (old folder)."""
    if not isinstance(data,dict):return
    server_jobs=data.get("jobs_done");server_cards=data.get("cards_processed")
    if not isinstance(server_jobs,int) and not isinstance(server_cards,int) and not isinstance(data.get("cards_processed_today"),int):return
    c=db();changed=[]
    try:
        local_done=c.execute("SELECT COUNT(*) n FROM jobs WHERE status='done'").fetchone()["n"]
        if isinstance(server_jobs,int) and server_jobs>0:
            row=c.execute("SELECT v FROM state WHERE k='jobs_done_baseline'").fetchone()
            baseline=int(row["v"] or 0) if row else 0
            want=max(baseline,server_jobs-local_done)
            if want!=baseline:
                c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('jobs_done_baseline',?)",(str(want),))
                changed.append(f"jobs done {local_done+want:,}")
        if isinstance(server_cards,int) and server_cards>0:
            row=c.execute("SELECT v FROM state WHERE k='cards_processed'").fetchone()
            processed=int(row["v"] or 0) if row else _cards_in(c,("done",))
            if server_cards>processed:
                c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('cards_processed',?)",(str(server_cards),))
                changed.append(f"cards processed {server_cards:,}")
        sc=data.get("cards_processed_today");sj=data.get("jobs_done_today")
        if data.get("today_date")==_et_today() and (isinstance(sc,int) or isinstance(sj,int)):
            td=_today_bucket(c)
            if isinstance(sc,int) and sc>(td.get("cards") or 0):td["cards"]=sc
            if isinstance(sj,int) and sj>(td.get("jobs") or 0):td["jobs"]=sj
            c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('processed_today',?)",(json.dumps(td),))
        c.commit()
    finally:c.close()
    if changed:log("info","Restored totals from CardFlow ("+", ".join(changed)+") - local folder was behind the server")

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
    td=_today_bucket(c);td["cards"]=(td.get("cards") or 0)+n;td["jobs"]=(td.get("jobs") or 0)+1
    c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('processed_today',?)",(json.dumps(td),))

def recover():
    c = db(); n = c.execute("UPDATE jobs SET status='pending' WHERE status='running'").rowcount
    c.commit(); c.close()
    if n: log("warn", f"Recovered {n} interrupted job(s) -> pending")
    return n


def submit(payload, priority=2, remote_id=None, status='pending'):
    key = _content_key(payload)
    c = db()
    row = c.execute("SELECT id,status,result FROM jobs WHERE dedupe=?", (key,)).fetchone()
    if row:
        # Same content under a new server id: reuse, never re-lookup.
        if remote_id:c.execute("UPDATE jobs SET remote_id=? WHERE id=?",(remote_id,row["id"]));c.commit()
        out={"id": row["id"], "status": row["status"], "duplicate": True}
        if row["result"]:
            try:out["result"]=json.loads(row["result"])
            except Exception:pass
        c.close(); return out
    jid = str(uuid.uuid4())[:8]; now = time.time()
    c.execute("INSERT INTO jobs(id,dedupe,priority,status,payload,created,updated,remote_id) VALUES(?,?,?,?,?,?,?,?)",
              (jid, key, priority, status, json.dumps(payload), now, now, remote_id))
    c.commit(); c.close()
    log("info", f"Job {jid} queued priority={priority} {_job_label(payload)}"
                + (f" (server {remote_id})" if remote_id else ""))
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
            # V0.5.22: stale flag + original price date ride at top
            # level too, so they cannot be lost behind a fresh
            # identity collected_at.
            result["price_stale"] = bool(price.get("stale"))
            result["price_collected_at"] = price.get("price_collected_at")
            result["price_collected_date"] = price.get("price_collected_date")
            result["price_age"] = price.get("price_age")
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
            out["price_stale"] = bool(price.get("stale"))
            out["price_collected_at"] = price.get("price_collected_at")
            out["price_collected_date"] = price.get("price_collected_date")
            out["price_age"] = price.get("price_age")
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
def _request(server, path, token, method="GET", data=None, timeout=30,
             live=None):
    """One API call. V0.5.22: a token is sent ONLY to the exact
    CardFlow HTTPS host (live) or a loopback test server (test) -
    never to any other configured address, and redirects (which
    could carry the Authorization header elsewhere) are refused."""
    if token:
        if live is True and not cardflow_live.is_allowed_live_url(server):
            raise ValueError("Refusing to send the device token anywhere "
                             "except https://cardflow-beta-production."
                             f"up.railway.app (got {server!r}). "
                             "Nothing was sent.")
        if live is False and not cardflow_live.is_loopback_url(server):
            raise ValueError("Test-mode token only goes to a loopback "
                             f"test server (got {server!r}). "
                             "Nothing was sent.")
        if live is None and not (cardflow_live.is_allowed_live_url(server)
                                 or cardflow_live.is_loopback_url(server)):
            raise ValueError(f"Refusing to send a token to {server!r}. "
                             "Nothing was sent.")
    req = urllib.request.Request(server.rstrip("/") + path, method=method,
                                 data=(json.dumps(data).encode()
                                       if data is not None else None))
    req.add_header("User-Agent", f"CardFlowSyncOS/{VERSION.split()[0]} (Grand Rapids Fun Co.)")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with cardflow_live.urlopen_no_redirect(req, timeout=timeout) as r:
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
        if local.get("duplicate") and local.get("result") is not None:
            meta.append((job,local["id"],-1,local["result"]));continue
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
                _sets=", ".join(sorted({_job_label(j.get("payload") or {}) for j,_,st,_n in meta if st>=0})[:5])
                log("warn",f"Watchdog: {stuck} card lookup(s) stuck "
                           f">{CHUNK_TIMEOUT}s in {_sets} - flagging them and moving on")
                for i in range(len(tasks)):
                    if results[i] is None:
                        results[i]={"found":False,"manual_review":True,
                            "note":"Lookup timed out on this computer; "
                                   "flagged for human check, will retry."}
                break
    done=[]
    for job,local_id,start,n in meta:
        payload=job.get("payload") or {}
        if start==-1:  # duplicate content: stored result, no re-lookup
            done.append((local_id,{"job_id":job["id"],"result":n}));continue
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
    _request(server, "/api/sync-os/heartbeat", token, "POST", {}, live=True)
    _pend=_pending_chunks()
    if _pend:  # resume unacked results first, no new claim yet
        for entry in list(_pend):
            _request(server, "/api/sync-os/result", token, "POST",
                     {"results": entry["results"],"chunk_id":entry["chunk_id"]}, timeout=45, live=True)
            _pend=[c for c in _pend if c.get("chunk_id")!=entry["chunk_id"]]
            _save_pending_chunks(_pend)
        log("info","Resent saved result chunk(s) after interruption - server dedupes by job")
    got = _request(server, "/api/sync-os/poll", token, "POST", {"limit": CLAIM, "cards": CLAIM_CARDS}, live=True)
    queue = got.get("jobs") or ([got["job"]] if got.get("job") else [])
    seen, jobs = set(), []
    for job in queue[:CLAIM]:
        if job.get("id") in seen: continue
        seen.add(job.get("id")); jobs.append(job)
    handled = 0
    if jobs:
        CONN["status"] = f"Connected to live CardFlow - working on {len(jobs)} jobs"
        _cards=sum(len((j.get("payload") or {}).get("cards") or []) or 1 for j in jobs)
        log("info", f"Working on {len(jobs)} jobs ({_cards} cards) from CardFlow: " + ", ".join(_job_label(j.get("payload") or {}) for j in jobs[:8]))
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
        # Idempotent resume: persist unsent chunks (stable chunk_id)
        # BEFORE sending; ack removes each. Restart resends only
        # unacked chunks; server dedupes by job_id.
        pending=_pending_chunks()
        for chunk in chunks:
            cid=hashlib.sha256(",".join(sorted(str(r["job_id"]) for r in chunk)).encode()).hexdigest()[:16]
            if cid not in {c.get("chunk_id") for c in pending}:
                pending.append({"chunk_id":cid,"results":chunk})
        _save_pending_chunks(pending)
        for ci,entry in enumerate(list(pending)):
            chunk=entry["results"]
            _sets=", ".join(sorted({_job_label({"kind":"set","game":r["result"].get("game"),"set_name":r["result"].get("set_name"),"cards":r["result"].get("cards")}) if r["result"].get("kind")=="set" else _job_label(r["result"]) for r in chunk})[:5])
            log("info",f"Sending results {ci+1}/{len(pending)} back to CardFlow ({_sets})")
            try:
                _request(server, "/api/sync-os/result", token, "POST",
                         {"results": chunk,"chunk_id":entry["chunk_id"]}, timeout=45, live=True)
            except urllib.error.HTTPError as e:
                if e.code not in (400, 404, 405):
                    raise
                for r in chunk:  # older server without bulk: one by one
                    _request(server, "/api/sync-os/result", token, "POST", r, timeout=60, live=True)
            pending=[c for c in pending if c.get("chunk_id")!=entry["chunk_id"]]
            _save_pending_chunks(pending)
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
        _found=sum(r["result"].get("found_count",1 if r["result"].get("found") else 0) for _,r in done);_manual=sum(r["result"].get("manual_count",0 if r["result"].get("found") else 1) for _,r in done)
        log("info", f"Live CardFlow: {handled} cards done ({_found} found, {_manual} need a human check), results sent back")
    return handled


def _poll_test(cfg, server, token):
    """Isolated test server contract (unchanged Phase 2 endpoints)."""
    _request(server, "/api/heartbeat", token, "POST", {}, live=False)
    got = _request(server, "/api/jobs/poll?limit=5", token, live=False)
    handled = 0
    for job in got.get("jobs", []):
        local = submit(job["payload"], job.get("priority", 2), remote_id=job["id"])
        result = lookup(job["payload"])
        _request(server, f"/api/jobs/{job['id']}/result", token, "POST", {"result": result}, live=False)
        _finish_local(local["id"], result)
        handled += 1
    CONN.update(status="Connected to isolated test server", mode="test",
                last_sync=time.time(),
                device_name=cfg.get("device_name") or None,
                device_id=cfg.get("device_id") or None, server=server)
    CONN["remote_done"] += handled
    if handled:
        log("info", f"Test server: {handled} cards done, results sent back")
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
    mode = cfg.get("mode") or ("live" if cardflow_live.is_allowed_live_url(server) else "test")
    if mode == "live" and not cardflow_live.is_allowed_live_url(server):
        CONN["status"] = ("Not connecting: the saved server address is not "
                          "the real CardFlow HTTPS address, so the device "
                          "token was not sent. Re-pair from START.")
        return 0
    if mode != "live" and not cardflow_live.is_loopback_url(server):
        CONN["status"] = ("Not connecting: test mode only talks to a "
                          "loopback test server; token not sent.")
        return 0
    if not _POLL_LOCK.acquire(blocking=False):
        return 0  # single-flight: never poll while results are sending
    try:
        return _poll_live(cfg, server, token) if mode == "live" else _poll_test(cfg, server, token)
    finally:
        _POLL_LOCK.release()


def cycle_wait(handled):
    # Full chunk -> next chunk immediately, continuous until queue empty.
    # Partial chunk -> 1s (refill may add more). Empty -> idle poll.
    if handled > 0: return 0  # V0.5.19 any work -> next chunk immediately  # full-ish chunk: next poll immediately
    if handled > 0: return 1
    return 2  # V0.5.19 empty queue: gentle poll, refill is server-side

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
                if _BACKOFF["outage"]:
                    log("info","CardFlow back - polling resumed");_BACKOFF.update(fails=0,outage=False)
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
                _BACKOFF["fails"]+=1;wait=poll_backoff(_BACKOFF["fails"])
                if not _BACKOFF["outage"]:
                    _BACKOFF["outage"]=True
                    log("error", f"Poll failed: HTTP {e.code} - backing off, will retry quietly")
            except Exception as e:
                slow = "timed out" in str(e).lower()
                CONN["status"] = (f"{where} was slow to answer - "
                                  "will try again automatically" if slow
                                  else f"{where} unreachable - will keep trying")
                _BACKOFF["fails"]+=1;wait=poll_backoff(_BACKOFF["fails"])
                if not _BACKOFF["outage"]:
                    _BACKOFF["outage"]=True
                    log("error", "CardFlow was slow to answer - backing off, nothing lost" if slow
                        else f"Could not reach CardFlow ({e}) - backing off")
        if max_cycles is None or cycles < max_cycles: time.sleep(wait)


CATALOG_CACHE={"at":0,"data":None,"running":False}
# V0.5.22: one lock owns every catalog fetch (forced + background).
# Before, a bare "running" flag raced: force could clear the flag a
# background fetch still owned, and two fetches could merge/save over
# each other. Now: background fetch is non-blocking (dashboard never
# waits), Refresh-now waits for the lock then does its own recount.
_CATALOG_LOCK=threading.Lock()
CATALOG_FILE=os.environ.get("SYNC_OS_CATALOG_CACHE",os.path.join(BASE,"sync_os_catalog_cache.json"))
def _merge_catalog(old,new):
    """Never downgrade: blank/zero/partial refresh keeps last good."""
    if not old or not old.get("games"):return new
    if not new or not new.get("games"):return old
    omap={g.get("game"):g for g in old["games"]};games=[]
    for g in new["games"]:
        o=omap.get(g.get("game"))
        if o and (o.get("cards") or 0)>0 and ((g.get("cards") or 0)==0 or g["cards"]<o["cards"]*0.98):
            games.append({**o,"stale":True,"stale_since":o.get("stale_since") or o.get("as_of") or o.get("checked_at")})
        else:games.append(g)
    out={**new,"games":games}
    if all((g.get("cards") or 0)>0 and not g.get("counting") for g in games) and all(g.get("photos") is not None for g in games):  # V0.5.24 partial count never claims complete
        tot={k:sum(g.get(k) or 0 for g in games) for k in ("cards","photos","prices")}
        out["overall"]={"cards":tot["cards"],"photos":tot["photos"],"prices":tot["prices"],
          "photo_pct":round(100*tot["photos"]/tot["cards"],2),"price_pct":round(100*tot["prices"]/tot["cards"],2),
          "gaps":(tot["cards"]-tot["photos"])+(tot["cards"]-tot["prices"]),"complete":True}
    elif (old.get("overall") or {}).get("cards"):out["overall"]=old["overall"]
    for k in ("jobs_pending","jobs_done"):
        if out.get(k) is None:out[k]=old.get(k) or 0
    for k in ("jobs_done","cards_processed","jobs_processed"):
        if (old.get(k) or 0)>(out.get(k) or 0):out[k]=old[k]
    out["cards_processed_complete"]=bool(out.get("cards_processed_complete") or old.get("cards_processed_complete"))
    if old.get("today_date")==out.get("today_date"):
        for k in ("cards_processed_today","jobs_done_today"):
            if (old.get(k) or 0)>(out.get(k) or 0):out[k]=old[k]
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
def _catalog_fetch_locked(force):
    """Fetch+merge+save. Caller must hold _CATALOG_LOCK."""
    data=CATALOG_CACHE["data"]
    cfg=load_config();server=cfg.get("server_url");token=cfg.get("device_token") or cfg.get("token","")
    if not (server and token and cardflow_live.is_allowed_live_url(server)):
        return None
    got=_request(server,"/api/sync-os/stats",token,"POST",{"force":bool(force)},
                 timeout=120 if force else 30,live=True)
    if got and got.get("games"):
        merged=_merge_catalog(CATALOG_CACHE["data"],got)
        restore_totals(merged)  # V0.5.24 fresh folder tiles restore from server
        merged["ok"]=True
        if force:merged["forced"]=True
        CATALOG_CACHE.update(at=time.time(),data=merged);_save_catalog(merged)
        return merged
    return got

def catalog_stats(force=False):
    """Catalog totals, fetched in the background so the dashboard
    never waits on CardFlow. Returns last good data, or a plain
    'counting' note while the first fetch runs. Retries every 15s
    until CardFlow answers, then refreshes every 60s.
    Refresh now (force) WAITS for any running fetch, then recounts
    and returns the new numbers (V0.5.21 behavior, V0.5.22 lock)."""
    now=time.time();data=CATALOG_CACHE["data"]
    if not data:
        data=_load_catalog()
        if data:
            CATALOG_CACHE["data"]=data;restore_totals(data)
    if force:
        if not _CATALOG_LOCK.acquire(timeout=150):
            return {"ok":False,"error":"a catalog refresh is already running - try again in a minute",
                    "games":(data or {}).get("games") or []}
        CATALOG_CACHE["running"]=True
        try:
            cfg=load_config();server=cfg.get("server_url");token=cfg.get("device_token") or cfg.get("token","")
            if not (server and token and cardflow_live.is_allowed_live_url(server)):
                return {"ok":False,"error":"not connected to CardFlow","games":(data or {}).get("games") or []}
            got=_catalog_fetch_locked(force=True)
            if got and got.get("games"):
                return got
            return {"ok":False,"error":"CardFlow did not return catalog totals","games":(data or {}).get("games") or []}
        except Exception as e:
            return {"ok":False,"error":str(e)[:200],"games":(data or {}).get("games") or []}
        finally:
            CATALOG_CACHE["running"]=False
            _CATALOG_LOCK.release()
    fresh=data and data.get("games") and now-CATALOG_CACHE["at"]<60
    if fresh:return data
    if data and now-CATALOG_CACHE["at"]<15:return data
    if not _CATALOG_LOCK.acquire(blocking=False):
        return data or {"computing":True,
            "message":"Counting catalog totals in CardFlow. This can take a minute the first time; jobs keep running."}
    CATALOG_CACHE["running"]=True
    def fetch():
        try:
            got=_catalog_fetch_locked(force=False)
            if got and got.get("games"):
                return
            if got and got.get("computing") and not (CATALOG_CACHE["data"] or {}).get("games"):
                CATALOG_CACHE.update(at=time.time(),data={"computing":True,
                    "message":got.get("message") or "Counting catalog totals in CardFlow."});return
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
            _CATALOG_LOCK.release()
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


# Original CardFlow logo (same image as the CardFlow site, never redrawn).
LOGO_DATA = "data:image/webp;base64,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"

PAGE = """<!doctype html><html><head><meta charset=utf-8><title>CardFlow Sync OS</title>
<style>body{font-family:system-ui;background:#07182b;color:#eaf4ff;margin:0;padding:24px}
h1{color:#35b9f3}h1 b{color:#b7ef35}.card{background:#0d2742;border:1px solid #1d4a73;border-radius:14px;padding:16px;margin:12px 0}
button{background:#35b9f3;border:0;border-radius:10px;padding:10px 16px;font-weight:700;cursor:pointer;margin-right:8px}
button.alt{background:#b7ef35}small{color:#9fc3e0}
.tiles{display:flex;gap:12px;flex-wrap:wrap}.tile{background:#0d2742;border:1px solid #1d4a73;border-radius:14px;padding:16px;min-width:140px;flex:1}
.tile .n{font-size:34px;font-weight:800}.tile .l{color:#9fc3e0}
table{width:100%;border-collapse:collapse}td,th{padding:6px 8px;border-bottom:1px solid #1d4a73;text-align:left}</style></head>
<body><div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap"><img src="__LOGO__" alt="CardFlow" style="height:64px;width:auto"><h1 style="margin:0">Sync OS</h1></div><p>V__VERSION__ Alpha · Live CardFlow connection (pair once with the code in CardFlow More/Admin settings) · Prices: TCGCSV feed (refresh every 48h default; age shown; listing prices never auto-changed) · eBay price manual review</p>
<div class=card id=auth_box style="display:none"><h3>This tab needs the private dashboard link</h3>
<p>Sync OS itself is still running - this old tab just does not have the private
link yet, so other websites cannot control Sync OS. <b>Update now did not remove
the START file</b> - it is still in the Sync OS folder on this computer. Press the
<b>Windows key</b>, type <b>START-CARDFLOW-SYNC-OS.bat</b>, and click the result -
it opens the dashboard the right way, nothing to type. From now on, Update now
reopens the private link by itself and this browser remembers it. (Or paste the
token from <b>sync_os_dashboard_token.txt</b> in that same folder:)</p>
<p><input id=auth_token size=48 placeholder="Paste dashboard token"> <button onclick="saveToken()">Use token</button></p></div>
<div class=card><button onclick="act('start')">Start</button><button onclick="act('pause')">Pause</button>
<button onclick="act('resume')">Resume</button><button onclick="act('stop')">Stop</button>
<button class=alt onclick="demo()">Add simulated jobs</button><button onclick="act('retry')">Retry failed</button></div>
<div class=card><h3>Update</h3>
<p><small>Checks GitHub for a newer Sync OS. Updating downloads it, backs up this version first, keeps your pairing and card data, and restarts by itself. No more manual ZIP downloads.</small></p>
<p>You're on <b>V__VERSION__ Alpha</b>. <span id=upd_status>Not checked yet.</span></p>
<button onclick="checkUpdate()">Check for update</button>
<button class=alt id=upd_btn onclick="applyUpdate()" disabled>Update now</button></div>
<div class=card><h3>Jobs</h3>
<p><small>One job can be a whole set of cards. Jobs count the work packets; cards count every card inside them. Totals are saved on this computer and keep counting across restarts. Today counts reset at midnight Eastern; lifetime totals never reset.</small></p>
<div class=tiles>
<div class=tile><div class=n id=pending>–</div><div class=l>Jobs waiting</div></div>
<div class=tile><div class=n id=done>–</div><div class=l>Jobs done</div></div>
<div class=tile><div class=n id=cards_waiting>–</div><div class=l>Cards waiting (in those jobs)</div></div>
<div class=tile><div class=n id=cards_processed>–</div><div class=l>Total cards processed</div></div>
<div class=tile><div class=n id=cards_today>–</div><div class=l>Cards processed today</div></div>
<div class=tile><div class=n id=jobs_today>–</div><div class=l>Jobs done today</div></div>
<div class=tile><div class=n id=failed>–</div><div class=l>Jobs failed</div></div>
<div class=tile><div class=n id=uptime>–</div><div class=l>Running (minutes)</div></div>
</div></div>
<div class=card><div id=conn>Checking connection…</div><small id=sync></small></div>
<div class=card><h3 style="display:inline-block;margin-right:10px">Catalog data (from CardFlow)</h3><button class=alt id=catalog_refresh onclick="refreshCatalog()">Refresh now</button> <small id=catalog_status></small><div id=catalog>Loading catalog…</div></div>
<div class=card><h3>Activity</h3>
<p><small>This screen shows the latest 20 lines. Every activity line is saved on this computer, and updating Sync OS keeps the saved log. Download the complete history as one text file:</small></p>
<p><button class=alt type=button onclick="downloadLog()">Download complete activity log</button></p>
<div id=log></div></div>
<div class=card><h3>Games we cover (top ten) &amp; settings</h3>
<p><small>All ten games use the same rules. The TCG feed is on for card info and price for every game. Extra backup sources stay off until their rules are checked; that does not change the main rules. Only exception: Yu-Gi-Oh searches by card number first.</small></p>
<table><thead><tr><th>Game</th><th>Catalog</th><th>Pricing</th></tr></thead><tbody>
__GAME_ROWS__
</tbody></table></div>
<div class=card><h3>Recent jobs</h3><table><thead><tr><th>Card</th><th>Status</th><th>Result</th></tr></thead>
<tbody id=jobs></tbody></table></div>
<script>
// V0.5.23 dashboard token: START and the updater restart open us with
// the token in the #fragment (never sent to a server). Keep it in this
// browser profile (localStorage, so bookmarks/new tabs after an update
// still work - session-only storage stranded the old tab in V0.5.22),
// strip it from the address bar, send it as a header on every call.
function storeToken(t){TOK=t||'';try{localStorage.setItem('sync_os_token',TOK)}catch(e){}
 try{sessionStorage.setItem('sync_os_token',TOK)}catch(e){}}
let TOK='';try{TOK=localStorage.getItem('sync_os_token')||''}catch(e){}
if(!TOK){try{TOK=sessionStorage.getItem('sync_os_token')||''}catch(e){}}
let _m=location.hash.match(/token=([^&]+)/);
if(_m){storeToken(decodeURIComponent(_m[1]));history.replaceState(null,'',location.pathname)}
else if(TOK){storeToken(TOK)}
const _fetch=window.fetch.bind(window);
window.fetch=async(u,o={})=>{o.headers={...(o.headers||{}),'X-Sync-OS-Token':TOK};
 let r=await _fetch(u,o);
 if(r.status===401){document.getElementById('auth_box').style.display='block'}
 return r};
function saveToken(){storeToken(document.getElementById('auth_token').value.trim());
 location.reload()}
async function downloadLog(){let r=await fetch('/api/log/download');
 if(!r.ok){document.getElementById('auth_box').style.display='block';return}
 let b=await r.blob();let a=document.createElement('a');
 a.href=URL.createObjectURL(b);a.download='cardflow-sync-os-activity.txt';a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),5000)}
async function act(a){await fetch('/api/'+a,{method:'POST'});load()}
async function demo(){await fetch('/api/demo',{method:'POST'});load()}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
async function load(){let d=await (await fetch('/api/stats')).json();
let ct=d.counters||{};pending.textContent=(ct.jobs_waiting??((d.counts.pending||0)+(d.counts.running||0))).toLocaleString();done.textContent=(ct.jobs_done??d.counts.done??0).toLocaleString();failed.textContent=(ct.jobs_failed??d.counts.failed??0).toLocaleString();cards_waiting.textContent=(ct.cards_waiting??0).toLocaleString();cards_processed.textContent=(ct.cards_processed??0).toLocaleString();cards_today.textContent=(ct.cards_processed_today??0).toLocaleString();jobs_today.textContent=(ct.jobs_done_today??0).toLocaleString();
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
let row=g=>g.cards==null?'<tr><td>'+esc(g.game)+'</td><td colspan=4>Counting…</td></tr>':'<tr><td>'+esc(g.game)+(g.counting?' <small>(counting…)</small>':g.stale?' <small>(last count)</small>':'')+'</td><td>'+g.cards.toLocaleString()+ch(g,'cards','')+'</td><td>'+g.photo_pct+'%'+ch(g,'photo_pct','%')+'</td><td>'+g.price_pct+'%'+ch(g,'price_pct','%')+'</td><td>'+g.gaps.toLocaleString()+ch(g,'gaps','')+'</td></tr>';
catalog.innerHTML='<p>Jobs on CardFlow: <b>'+cat.jobs_pending+'</b> waiting · <b>'+cat.jobs_done+'</b> done · Price refresh every '+cat.refresh_hours+' hours · Next daily missing check: '+esc((cat.next_daily_recheck||'').slice(0,16).replace('T',' '))+' UTC · Next price refresh: '+esc((cat.next_price_refresh||'manual').slice(0,16).replace('T',' '))+(cat.next_price_refresh?' UTC':'')+'</p>'
+'<table><thead><tr><th>Game</th><th>Total cards</th><th>With photo</th><th>With price</th><th>Gaps left</th></tr></thead><tbody>'
+cat.games.map(row).join('')+row({...cat.overall,game:'All games'})+'</tbody></table>'
+(cat.yesterday?'<small>Change is vs yesterday ('+esc(cat.yesterday.date)+').</small>':'<small>First snapshot saved today — yesterday-vs-today starts tomorrow.</small>')}
else if(!catalog.querySelector('table'))catalog.textContent=(cat&&cat.message)?cat.message:'Catalog data not available yet (connect to live CardFlow first).';
log.innerHTML=d.log.map(l=>'<div><small>'+new Date(l.ts*1000).toLocaleTimeString()+'</small> '+esc(l.msg)+'</div>').join('')}

async function refreshCatalog(){catalog_refresh.disabled=true;catalog_status.textContent='Refreshing catalog stats - counting now, this can take a minute…';try{let r=await fetch('/api/catalog/refresh',{method:'POST'});let j=await r.json();await load();catalog_status.textContent=j.ok?((j.counting_games&&j.counting_games.length)?'Counting the newer games - numbers shown are the count so far and keep updating.':'Refreshed '+new Date().toLocaleTimeString()+' - comparing vs yesterday.'):'Refresh did not finish - showing last count. Try again.'}catch(e){catalog_status.textContent='Refresh failed - try again.'}catalog_refresh.disabled=false}
async function checkUpdate(){upd_status.textContent='Checking GitHub…';try{let d=await (await fetch('/api/update/check')).json();
if(d.error){upd_status.textContent='Check failed: '+d.error;return}
upd_status.textContent=d.update_available?('Update available: V'+d.latest+' Alpha'):'You are up to date (latest V'+d.latest+').';
upd_btn.disabled=!d.update_available}catch(e){upd_status.textContent='Check failed - are you online?'}}
async function waitForUpdate(version){for(let i=0;i<60;i++){
 await new Promise(r=>setTimeout(r,1000));
 try{let h=await (await _fetch('/api/health')).json();
  if(h.ok&&(!version||String(h.version).startsWith(version))){location.reload();return}}catch(e){}}
 upd_status.textContent='Update installed, but this tab could not reconnect. The private dashboard should have reopened by itself - if not, press the Windows key, type START-CARDFLOW-SYNC-OS.bat, and click the result.'}
async function applyUpdate(){if(!confirm('Download and install the update? Sync OS will restart and reopen the dashboard by itself. Your pairing and data stay.'))return;
upd_btn.disabled=true;upd_status.textContent='Downloading and installing… Sync OS will restart and reopen the private dashboard by itself.';
try{let d=await (await fetch('/api/update/apply',{method:'POST'})).json();
if(d.error){upd_status.textContent='Update failed, nothing changed: '+d.error;upd_btn.disabled=false;return}
if(d.dashboard_token)storeToken(d.dashboard_token);
upd_status.textContent='Updated to V'+d.version+' - restarting… the private dashboard will reopen by itself and this tab will refresh.';
waitForUpdate(d.version)}catch(e){upd_status.textContent='Restarting… the private dashboard will reopen by itself.';waitForUpdate('')}}
checkUpdate();
load();setInterval(load,2000)</script></body></html>"""
# Dashboard game rows come from the one scope list (cardflow_live.GAMES).
PAGE = PAGE.replace("__VERSION__", VERSION.split()[0])
PAGE = PAGE.replace("__LOGO__", LOGO_DATA)
PAGE = PAGE.replace("__GAME_ROWS__", "\n".join(
    f"<tr><td>{g['game']}</td><td>{g['catalog']}</td><td>{g['pricing']}</td></tr>"
    for g in cardflow_live.GAMES))


_DASH_TOKEN = None
def dash_token():
    global _DASH_TOKEN
    if _DASH_TOKEN is None:
        _DASH_TOKEN = dashboard_auth.ensure_token(BASE)
    return _DASH_TOKEN


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _gate(self, need_token=True):
        """V0.5.22: Host must be this loopback dashboard (DNS
        rebinding), browser Origin must be this dashboard (CSRF),
        and every /api/ call except health needs the dashboard
        token header (other websites/local apps cannot control
        Sync OS). Returns True when the request may proceed."""
        if not dashboard_auth.host_ok(self.headers.get("Host"), PORT):
            self.send_json({"error": "bad host"}, 403); return False
        if not dashboard_auth.origin_ok(self.headers.get("Origin"), PORT):
            self.send_json({"error": "bad origin"}, 403); return False
        if need_token and not dashboard_auth.token_matches(
                self.headers.get(dashboard_auth.TOKEN_HEADER), dash_token()):
            self.send_json({"error": "dashboard token needed - open "
                                     "Sync OS from START-CARDFLOW-SYNC-OS.bat"}, 401)
            return False
        return True

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/api/health":
            if not self._gate(need_token=False): return
            cfg = load_config()
            return self.send_json({"ok": True, "version": VERSION,
                                   "mode": CONN["mode"] or cfg.get("mode") or None})
        if p.startswith("/api/"):
            if not self._gate(): return
        elif not self._gate(need_token=False):
            return
        if p == "/api/stats": return self.send_json(stats())
        if p in ("/api/log/download", "/activity-log.txt"):
            b = activity_log_text().encode("utf-8")
            fname = ("cardflow-sync-os-activity-"
                     + time.strftime("%Y%m%d-%H%M%S") + ".txt")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(b); return
        if p == "/api/update/check":
            try: return self.send_json(updater.check_latest())
            except Exception as e: return self.send_json({"error": str(e)})
        b = PAGE.encode(); self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        p = urlparse(self.path).path
        if not self._gate(): return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            return self.send_json({"error": "bad content length"}, 400)
        if length > 1024 * 1024:
            return self.send_json({"error": "request too large"}, 413)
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
        elif p == "/api/catalog/refresh":
            got=catalog_stats(force=True);return self.send_json({"ok":bool(got.get("ok")),"refreshing":False,"error":got.get("error"),"last_check":got.get("last_check")})
        elif p == "/api/update/apply":
            try:
                result = updater.download_and_apply()
            except Exception as e:
                return self.send_json({"error": str(e)})
            if not result.get("applied"):
                return self.send_json({"error": "Already up to date."})
            # Authenticated dashboard only (gate above): hand this tab
            # the token to remember before the restart, so it can
            # never be stranded on the token prompt after Update now.
            result = {**result, "dashboard_token": dash_token()}
            self.send_json(result)
            threading.Thread(
                target=lambda: (time.sleep(1),
                                updater.restart(port=PORT)),
                daemon=True).start()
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
    dash_token()  # create the token file before START opens the page
    print(f"CardFlow Sync OS {VERSION} dashboard: http://127.0.0.1:{PORT} "
          "(open it from START-CARDFLOW-SYNC-OS.bat - it uses the "
          "private dashboard link automatically)")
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
