#!/usr/bin/env python3
"""Phase 4 pricing: TCGCSV authorized daily feed (never scrape TCGplayer).

Terms/format checked 2026-12-22, see SOURCE-REGISTRY.md:
- Updated once/day; check last-updated.txt, sync at most once/24h, store
  responses locally, backend only (this app), custom User-Agent,
  100ms between requests, >10,000 requests/day may be banned.
- FAQ: permission implicit, no attribution required (link appreciated).
- Prices join products by productId + subTypeName (finish). USD.
- marketPrice is NOT condition-specific: it centers roughly on Near Mint /
  Lightly Played for newer cards. So: Near Mint (or unspecified, labeled)
  gets the market price with that basis stated; any other condition is
  flagged manual review - a Near Mint price is never substituted.
- Exact printing only: game category + set (abbreviation or exact set name)
  + card name + collector number + finish subType. Ambiguous/missing =
  manual review, nothing invented, no substitute finish/printing.
- 7-day reuse: a saved price <=7 days old is reused with no fetch.
  Older = refresh; if refresh fails, the old price returns flagged stale.
- eBay lowest Buy It Now + shipping: no authorized source configured
  (Browse API needs approved production access + keyset). Flagged manual
  review; eBay is never scraped.
"""
import json, re, sqlite3, threading, time, urllib.request, urllib.error

VERSION = "0.4.0"
USER_AGENT = "CardFlowSyncOS/0.4.0 (Grand Rapids Fun Co.; pricing lookup)"
BASE = "https://tcgcsv.com"
MIN_GAP = 0.1          # docs: include time.sleep(100ms) in update loop
FEED_CACHE_S = 24 * 3600
PRICE_REUSE_S = 7 * 24 * 3600
_lock = threading.Lock()
_last_call = [0.0]

CATEGORIES = {"magic": 1, "magicthegathering": 1, "mtg": 1, "pokemon": 3,
              "yugioh": 2, "onepiece": 68, "onepiececardgame": 68}
# Requested finish -> exact TCGCSV subTypeName(s). No substitute finishes.
FINISH_SUBTYPES = {
    "": ["Normal"], "normal": ["Normal"], "nonfoil": ["Normal"],
    "non-foil": ["Normal"], "regular": ["Normal"], "unlimited": ["Unlimited"],
    "1st edition": ["1st Edition"], "first edition": ["1st Edition"],
    "foil": ["Foil"], "holofoil": ["Holofoil"], "holo": ["Holofoil"],
    "reverse holofoil": ["Reverse Holofoil"],
    "reverse holo": ["Reverse Holofoil"],
    "etched": ["Etched Foil"], "etched foil": ["Etched Foil"],
}
NEAR_MINT = {"", "near mint", "nm", "mint", "near-mint"}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _num_norm(s):
    """Collector numbers compare letters+numbers, leading zeros ignored."""
    parts = re.split(r"[^a-z0-9]+", str(s or "").lower())
    return "/".join(str(int(p)) if p.isdigit() else p for p in parts if p)


def _db(path):
    c = sqlite3.connect(path); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS price_cache(
      cache_key TEXT PRIMARY KEY, game TEXT, name TEXT, set_code TEXT,
      set_name TEXT, number TEXT, finish TEXT, condition TEXT,
      market_price REAL, low_price REAL, mid_price REAL, product_id INTEGER,
      sub_type TEXT, source TEXT, source_url TEXT, feed_updated TEXT,
      collected_at REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS tcgcsv_feed_cache(
      cache_key TEXT PRIMARY KEY, data TEXT, feed_updated TEXT, fetched_at REAL)""")
    c.commit(); return c


def _fetch(url, opener=None):
    with _lock:
        wait = MIN_GAP - (time.time() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
    req = urllib.request.Request(url)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json;q=0.9,*/*;q=0.8")
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=20) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise RuntimeError(f"TCGCSV HTTP {e.code} (throttled/blocked). "
                               "Stopping, not retrying through it.")
        raise RuntimeError(f"TCGCSV HTTP {e.code}")


def _feed_json(c, key, url, opener=None, now=None):
    """Daily-feed cache: reuse <24h with zero requests. Older: check
    last-updated.txt first; unchanged feed = reuse, no re-download."""
    now = now or time.time()
    row = c.execute("SELECT * FROM tcgcsv_feed_cache WHERE cache_key=?",
                    (key,)).fetchone()
    if row and now - row["fetched_at"] < FEED_CACHE_S:
        return json.loads(row["data"]), row["feed_updated"]
    feed_updated = _fetch(f"{BASE}/last-updated.txt", opener).decode().strip()
    if row and row["feed_updated"] == feed_updated:
        c.execute("UPDATE tcgcsv_feed_cache SET fetched_at=? WHERE cache_key=?",
                  (now, key)); c.commit()
        return json.loads(row["data"]), feed_updated
    data = json.loads(_fetch(url, opener))
    results = data.get("results", [])
    c.execute("INSERT OR REPLACE INTO tcgcsv_feed_cache VALUES(?,?,?,?)",
              (key, json.dumps(results), feed_updated, now)); c.commit()
    return results, feed_updated


def _manual(reason):
    return {"found": False, "manual_review": True, "source": "TCGCSV (authorized feed)",
            "note": reason, "collected_at": time.time(),
            "ebay": _ebay_manual()}


def _ebay_manual():
    return {"found": False, "manual_review": True,
            "note": "eBay lowest Buy It Now + shipping: no authorized source "
                    "configured yet (Browse API needs approved production "
                    "access + keyset). Flagged for manual review; eBay is "
                    "never scraped."}


def _result(row, cached, stale=False):
    return {"found": True, "cached": cached, "stale": stale,
            "market_price": row["market_price"], "low_price": row["low_price"],
            "mid_price": row["mid_price"], "currency": "USD",
            "product_id": row["product_id"], "sub_type": row["sub_type"],
            "finish": row["finish"], "condition": row["condition"],
            "condition_basis": "TCGplayer market price is not condition-specific; "
                               "it centers roughly on Near Mint/Lightly Played. "
                               "Shown for Near Mint only.",
            "source": row["source"], "source_url": row["source_url"],
            "feed_updated": row["feed_updated"],
            "collected_at": row["collected_at"],
            "age_days": round((time.time() - row["collected_at"]) / 86400, 2),
            **({"note": "Price is over 7 days old and refresh failed - "
                        "flagged stale, verify before listing."} if stale else {}),
            "ebay": _ebay_manual()}


def lookup_price(payload, db_path, opener=None, now=None):
    now = now or time.time()
    game = _norm(payload.get("game"))
    name = str(payload.get("name", "")).strip()
    set_code = str(payload.get("set_code") or "").strip()
    set_name = str(payload.get("set_name") or payload.get("set") or "").strip()
    number = str(payload.get("number", "")).strip()
    finish_in = str(payload.get("finish", "")).strip().lower()
    condition_in = str(payload.get("condition", "")).strip().lower()
    if game not in CATEGORIES:
        return _manual(f"No TCGCSV category mapped for game "
                       f"'{payload.get('game')}'. Manual review; nothing invented.")
    if condition_in not in NEAR_MINT:
        return _manual(f"TCGCSV market price has no '{payload.get('condition')}' "
                       "condition split, and a Near Mint price is never "
                       "substituted. Manual review for this condition.")
    subtypes = FINISH_SUBTYPES.get(finish_in)
    if subtypes is None:
        return _manual(f"Unknown finish '{payload.get('finish')}'. "
                       "No substitute finish used; manual review.")
    if not (name and number and (set_code or set_name)):
        return _manual("Pricing needs exact name, set, and collector number. "
                       "Nothing guessed; manual review.")
    condition = "Near Mint"
    key = "|".join([game, _norm(set_code or set_name), _num_norm(number),
                    _norm(subtypes[0]), _norm(name), _norm(condition)])
    c = _db(db_path)
    try:
        row = c.execute("SELECT * FROM price_cache WHERE cache_key=?",
                        (key,)).fetchone()
        if row and now - row["collected_at"] <= PRICE_REUSE_S:
            return _result(dict(row), cached=True)   # 7-day reuse, no fetch
        try:
            fresh = _fetch_price(c, payload, game, name, set_code, set_name,
                                 number, subtypes, condition, key, opener, now)
        except Exception as e:
            if row:  # refresh failed: old price, plainly flagged stale
                return _result(dict(row), cached=True, stale=True)
            return _manual(f"TCGCSV lookup failed ({e}). Manual review; "
                           "nothing invented.")
        if fresh.get("found"):
            return fresh
        if row:
            return _result(dict(row), cached=True, stale=True)
        return fresh
    finally:
        c.close()


def _fetch_price(c, payload, game, name, set_code, set_name, number,
                 subtypes, condition, key, opener, now):
    cat = CATEGORIES[game]
    groups, feed_updated = _feed_json(
        c, f"groups:{cat}", f"{BASE}/tcgplayer/{cat}/groups", opener, now)
    matches = [g for g in groups
               if (set_code and _norm(g.get("abbreviation")) == _norm(set_code))
               or (set_name and _norm(g.get("name")) == _norm(set_name))]
    if set_code and set_name:
        both = [g for g in matches
                if _norm(g.get("abbreviation")) == _norm(set_code)
                and _norm(g.get("name")) == _norm(set_name)]
        matches = both or matches
    if not matches:
        return _manual(f"Set '{set_code or set_name}' not found in TCGCSV "
                       f"for this game. Manual review; nothing invented.")
    if len(matches) > 1:
        return _manual(f"Set '{set_code or set_name}' matches "
                       f"{len(matches)} TCGCSV sets - ambiguous. "
                       "Manual review; no set guessed.")
    group = matches[0]
    products, feed_updated = _feed_json(
        c, f"products:{cat}:{group['groupId']}",
        f"{BASE}/tcgplayer/{cat}/{group['groupId']}/products", opener, now)
    exact = []
    for p in products:
        ext = {e.get("name"): e.get("value") for e in p.get("extendedData") or []}
        if _norm(p.get("name")) == _norm(name) and \
                _num_norm(ext.get("Number")) == _num_norm(number):
            exact.append(p)
    if not exact:
        return _manual(f"'{name}' #{number} not found in TCGCSV set "
                       f"'{group['name']}'. Manual review; nothing invented.")
    if len(exact) > 1:
        return _manual(f"'{name}' #{number} matches {len(exact)} TCGCSV "
                       "products in this set - ambiguous printing. "
                       "Manual review; nothing guessed.")
    product = exact[0]
    prices, feed_updated = _feed_json(
        c, f"prices:{cat}:{group['groupId']}",
        f"{BASE}/tcgplayer/{cat}/{group['groupId']}/prices", opener, now)
    rows = [r for r in prices if r.get("productId") == product["productId"]
            and r.get("subTypeName") in subtypes]
    if not rows:
        avail = sorted({r.get("subTypeName") for r in prices
                        if r.get("productId") == product["productId"]})
        return _manual(f"'{name}' #{number} has no '{subtypes[0]}' price in "
                       f"TCGCSV (available: {', '.join(avail) or 'none'}). "
                       "No substitute finish used; manual review.")
    r = rows[0]
    if r.get("marketPrice") is None:
        return _manual(f"TCGCSV market price is empty for '{name}' #{number} "
                       f"({r['subTypeName']}) - low sales volume. "
                       "Manual review; no price invented.")
    rec = {"cache_key": key, "game": payload.get("game"), "name": product["name"],
           "set_code": group.get("abbreviation") or set_code,
           "set_name": group["name"], "number": number,
           "finish": r["subTypeName"], "condition": condition,
           "market_price": r["marketPrice"], "low_price": r.get("lowPrice"),
           "mid_price": r.get("midPrice"), "product_id": product["productId"],
           "sub_type": r["subTypeName"], "source": "TCGCSV (authorized feed)",
           "source_url": product.get("url", ""), "feed_updated": feed_updated,
           "collected_at": now}
    c.execute("""INSERT OR REPLACE INTO price_cache VALUES
      (:cache_key,:game,:name,:set_code,:set_name,:number,:finish,:condition,
       :market_price,:low_price,:mid_price,:product_id,:sub_type,:source,
       :source_url,:feed_updated,:collected_at)""", rec); c.commit()
    return _result(rec, cached=False)
