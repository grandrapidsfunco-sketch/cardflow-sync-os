#!/usr/bin/env python3
"""Phase 3 catalog: Scryfall (Magic only). Exact printing lookup, local cache.

Terms/rate limits checked 2026-12-22, see SOURCE-REGISTRY.md.
- Endpoint /cards/{set}/{number}: 'all other methods' 10/sec -> 100ms gap.
- Identifying User-Agent + Accept header on every request.
- Cache verified data locally (Scryfall asks >=24h; permanent catalog facts
  are reused, not refetched).
- Images: store URL reference + rights status only. Never download/redistribute.
- Unknown/conflict: flagged, never invented, never silently overwritten.
"""
import json, os, re, sqlite3, threading, time, urllib.request, urllib.error

VERSION = "0.5.23"
USER_AGENT = "CardFlowSyncOS/0.5.23 (Grand Rapids Fun Co.; catalog lookup)"
API = "https://api.scryfall.com"
MIN_GAP = 0.1  # 100ms, /cards/{set}/{number} is 10/sec class
_lock = threading.Lock()
_last_call = [0.0]

FINISH_MAP = {"nonfoil": "nonfoil", "non-foil": "nonfoil", "normal": "nonfoil",
              "regular": "nonfoil", "foil": "foil", "etched": "etched",
              "etched foil": "etched", "gilded": "gilded", "surge foil": "surge_foil"}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


_DB_INIT=set(); _DB_INIT_LOCK=threading.Lock()
def cache_db(path):
    c = sqlite3.connect(path, timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    if path in _DB_INIT: return c
    with _DB_INIT_LOCK:
        if path in _DB_INIT: return c
        _cache_init(c); _DB_INIT.add(path); return c

def _cache_init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS catalog(
      internal_id TEXT PRIMARY KEY, game TEXT, name TEXT, set_code TEXT, set_name TEXT,
      collector_number TEXT, finish TEXT, finishes TEXT, rarity TEXT, released_at TEXT,
      language TEXT, scryfall_id TEXT, oracle_id TEXT, tcgplayer_id INTEGER,
      image_url TEXT, image_rights TEXT, source TEXT, source_url TEXT,
      verified_at REAL, confidence REAL, data TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS catalog_conflicts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, internal_id TEXT,
      field TEXT, cached TEXT, incoming TEXT, source TEXT, status TEXT DEFAULT 'open')""")
    c.commit(); return c


def _fetch(set_code, number, opener=None):
    """One Scryfall call, rate-limited. Returns (status, json_or_None)."""
    with _lock:
        wait = MIN_GAP - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
    url = f"{API}/cards/{set_code.lower()}/{number}"
    req = urllib.request.Request(url)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json;q=0.9,*/*;q=0.8")
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=15) as r:
            return 200, json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 404, None
        if e.code == 429:  # respect it: stop, do not retry through it
            raise RuntimeError("Scryfall rate limit (429). Pausing lookups, not retrying.")
        raise RuntimeError(f"Scryfall HTTP {e.code}")


def _record(card, finish):
    img = (card.get("image_uris") or {}).get("normal")
    if not img and card.get("card_faces"):
        img = (card["card_faces"][0].get("image_uris") or {}).get("normal")
    return {
        "internal_id": f"magic:{card['set']}:{card['collector_number']}:{finish}",
        "game": "Magic", "name": card["name"], "set_code": card["set"].upper(),
        "set_name": card.get("set_name"), "collector_number": str(card["collector_number"]),
        "finish": finish, "finishes": card.get("finishes", []),
        "rarity": card.get("rarity"), "released_at": card.get("released_at"),
        "language": card.get("lang", "en"), "scryfall_id": card["id"],
        "artwork_id": card.get("illustration_id") or card.get("artist") or "",
        "oracle_id": card.get("oracle_id"), "tcgplayer_id": card.get("tcgplayer_id"),
        "image_url": img,
        "image_rights": "URL reference only - not downloaded/redistributed; "
                        "Wizards of the Coast IP via Scryfall, display per Scryfall terms",
        "source": "Scryfall API", "source_url": card.get("scryfall_uri"),
        "confidence": 1.0,
    }


def _store(c, rec, raw):
    """Insert verified printing. Existing row: compare, flag conflicts, keep cached."""
    row = c.execute("SELECT * FROM catalog WHERE internal_id=?", (rec["internal_id"],)).fetchone()
    if row:
        conflicts = []
        for f in ("name", "set_name", "rarity", "scryfall_id"):
            if str(row[f]) != str(rec.get(f)):
                conflicts.append(f)
                c.execute("INSERT INTO catalog_conflicts(ts,internal_id,field,cached,incoming,source)"
                          " VALUES(?,?,?,?,?,?)",
                          (time.time(), rec["internal_id"], f, str(row[f]), str(rec.get(f)), rec["source"]))
        c.commit()
        return dict(row), conflicts
    rec = {**rec, "verified_at": time.time()}
    c.execute("""INSERT INTO catalog(internal_id,game,name,set_code,set_name,collector_number,
      finish,finishes,rarity,released_at,language,scryfall_id,oracle_id,tcgplayer_id,
      image_url,image_rights,source,source_url,verified_at,confidence,data)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (rec["internal_id"], rec["game"], rec["name"], rec["set_code"], rec["set_name"],
       rec["collector_number"], rec["finish"], json.dumps(rec["finishes"]), rec["rarity"],
       rec["released_at"], rec["language"], rec["scryfall_id"], rec["oracle_id"],
       rec["tcgplayer_id"], rec["image_url"], rec["image_rights"], rec["source"],
       rec["source_url"], rec["verified_at"], rec["confidence"], json.dumps(raw)))
    c.commit()
    return rec, []


def lookup_magic(payload, db_path, opener=None, force_refresh=False):
    """Exact name+set code+collector number+finish. No guessing."""
    name = str(payload.get("name", "")).strip()
    set_code = str(payload.get("set_code") or payload.get("set") or "").strip()
    number = str(payload.get("number", "")).strip()
    finish = FINISH_MAP.get(str(payload.get("finish", "nonfoil")).strip().lower())
    base = {"game": "Magic", "source": "Scryfall API", "simulated": False,
            "collected_at": time.time()}
    if not (name and set_code and number):
        return {**base, "found": False, "confidence": 0,
                "note": "Magic lookup needs exact name, set code, and collector number. Nothing guessed."}
    if finish is None:
        return {**base, "found": False, "confidence": 0,
                "note": f"Unknown finish '{payload.get('finish')}'. Nothing guessed."}
    internal_id = f"magic:{set_code.lower()}:{number}:{finish}"
    c = cache_db(db_path)
    try:
        if not force_refresh:
            row = c.execute("SELECT * FROM catalog WHERE internal_id=?", (internal_id,)).fetchone()
            if row:  # verified permanent facts: reuse, do not refetch
                if _norm(row["name"]) != _norm(name):
                    return {**base, "found": False, "conflict": True, "confidence": 0,
                            "note": f"Conflict: {set_code.upper()} #{number} is '{row['name']}' "
                                    f"in verified catalog, not '{name}'. Flagged, not overwritten."}
                return {**base, "found": True, "cached": True, "name": row["name"],
                        "set": row["set_name"], "set_code": row["set_code"],
                        "number": row["collector_number"], "finish": row["finish"],
                        "rarity": row["rarity"], "image_url": row["image_url"],
                        "language": row["language"],
                        "image_rights": row["image_rights"], "source_url": row["source_url"],
                        "verified_at": row["verified_at"], "confidence": row["confidence"],
                        "artwork_id": (json.loads(row["data"] or "{}").get("illustration_id") or "")}
        status, card = _fetch(set_code, number, opener)
        if status == 404 or not card:
            return {**base, "found": False, "confidence": 0,
                    "note": f"Not found on Scryfall: {set_code.upper()} #{number}. Nothing invented."}
        if _norm(card["name"]) != _norm(name):
            return {**base, "found": False, "conflict": True, "confidence": 0,
                    "note": f"Conflict: {set_code.upper()} #{number} is '{card['name']}' "
                            f"on Scryfall, not '{name}'. Flagged for review, not saved as {name}."}
        finishes = card.get("finishes", [])
        if finish not in finishes:
            return {**base, "found": False, "conflict": True, "confidence": 0,
                    "note": f"{card['name']} {set_code.upper()} #{number} does not come in "
                            f"'{finish}' (available: {', '.join(finishes)}). No substitute used."}
        rec, conflicts = _store(c, _record(card, finish), card)
        return {**base, "found": True, "cached": False, "name": rec["name"],
                "set": rec["set_name"], "set_code": rec["set_code"],
                "number": rec["collector_number"], "finish": finish,
                "rarity": rec["rarity"], "image_url": rec["image_url"],
                "language": rec.get("language",""), "artwork_id": rec.get("artwork_id",""),
                "image_rights": rec["image_rights"], "source_url": rec["source_url"],
                "verified_at": rec.get("verified_at"), "confidence": 1.0,
                **({"conflicts_flagged": conflicts} if conflicts else {})}
    finally:
        c.close()
