#!/usr/bin/env python3
"""TCGCSV authorized daily feed: PRIMARY identity + price source
(Dustin 2026-12-22, same as current CardFlow; Scryfall etc. are
 gap-fill only). Never scrape TCGplayer.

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
- Refresh policy (Dustin, 2026-12-22): default every 48 hours,
  configurable 24h / 48h / 72h / 7d / manual-only. A price inside its
  window is reused with no fetch. Refresh jobs are distributed over time
  (never all at once), owned/listed cards first, using bulk group feed
  files - one bulk file refreshes a whole set, catalog data is never
  re-downloaded for a price update. If a refresh is unavailable the last
  known price is retained and returned with its age plainly shown.
- A refreshed market price NEVER auto-revises a live listing price.
  Listing prices change only when Dustin/seller approves.
- eBay lowest Buy It Now + shipping: no authorized source configured
  (Browse API needs approved production access + keyset). Flagged manual
  review; eBay is never scraped.
"""
import datetime, json, re, sqlite3, threading, time, urllib.request, urllib.error

VERSION = "0.5.22"
USER_AGENT = "CardFlowSyncOS/0.5.22 (Grand Rapids Fun Co.; pricing lookup)"
BASE = "https://tcgcsv.com"
MIN_GAP = 0.1          # docs: include time.sleep(100ms) in update loop
FEED_CACHE_S = 24 * 3600
REFRESH_POLICIES = {"24h": 24*3600, "48h": 48*3600, "72h": 72*3600,
                    "7d": 7*24*3600, "manual": None}
DEFAULT_REFRESH_POLICY = "48h"
PRICE_REUSE_S = REFRESH_POLICIES[DEFAULT_REFRESH_POLICY]
NEVER_AUTO_REVISE_LISTING = True


def refresh_window(policy=None):
    """Seconds between refreshes, or None for manual-only. Unknown = 48h."""
    return REFRESH_POLICIES.get(str(policy or DEFAULT_REFRESH_POLICY).lower(),
                                PRICE_REUSE_S)


def age_label(collected_at, now=None):
    secs = max(0, (now or time.time()) - (collected_at or 0))
    if secs < 3600: return f"{int(secs//60)}m old"
    if secs < 86400: return f"{secs/3600:.1f}h old".replace(".0h", "h")
    return f"{secs/86400:.1f}d old".replace(".0d", "d")
_lock = threading.Lock()
_last_call = [0.0]

# Category IDs verified live from https://tcgcsv.com/tcgplayer/categories
# on 2026-12-22. All top-ten games use this same primary feed/pipeline.
# "Dragon Ball" defaults to the current Fusion World category (80);
# Masters (27) is available only when named explicitly, never guessed.
CATEGORIES = {
    "magic": 1, "magicthegathering": 1, "mtg": 1,
    "yugioh": 2, "pokemon": 3,
    "weissschwarz": 20,
    "dragonballsupermasters": 27, "dragonballmasters": 27,
    "fleshandblood": 62, "fleshblood": 62, "fab": 62,
    "digimon": 63, "digimoncardgame": 63,
    "onepiece": 68, "onepiececardgame": 68,
    "lorcana": 71, "disneylorcana": 71, "lorcanatcg": 71,
    "starwarsunlimited": 79, "swu": 79,
    "dragonball": 80, "dragonballsuperfusionworld": 80,
    "dragonballfusionworld": 80, "fusionworld": 80,
}
TOP_TEN_CATEGORY_IDS = {
    "Pokemon": 3, "Magic": 1, "Yu-Gi-Oh": 2, "One Piece": 68,
    "Lorcana": 71, "Digimon": 63, "Weiss Schwarz": 20,
    "Flesh and Blood": 62, "Star Wars Unlimited": 79,
    "Dragon Ball": 80,
}
# Requested finish -> exact TCGCSV subTypeName(s), in preference order.
# Generic scan words are translated to each game's own feed finish name
# (e.g. Lorcana "Foil" = Cold Foil); a different printing/edition is
# never silently substituted. Exact feed names are also accepted as-is.
FINISH_SUBTYPES = {
    "": ["Normal"], "normal": ["Normal"], "nonfoil": ["Normal"],
    "non-foil": ["Normal"], "regular": ["Normal"], "unlimited": ["Unlimited"],
    "1st edition": ["1st Edition"], "first edition": ["1st Edition"],
    "foil": ["Foil"], "holofoil": ["Holofoil"], "holo": ["Holofoil"],
    "reverse holofoil": ["Reverse Holofoil"],
    "reverse holo": ["Reverse Holofoil"],
    "etched": ["Etched Foil"], "etched foil": ["Etched Foil"],
    "cold foil": ["Cold Foil"], "rainbow foil": ["Rainbow Foil"],
    "unlimited edition normal": ["Unlimited Edition Normal"],
    "1st edition normal": ["1st Edition Normal"],
    "unlimited edition rainbow foil": ["Unlimited Edition Rainbow Foil"],
    "1st edition rainbow foil": ["1st Edition Rainbow Foil"],
    "unlimited edition cold foil": ["Unlimited Edition Cold Foil"],
    "1st edition cold foil": ["1st Edition Cold Foil"],
}
GAME_FINISH_SUBTYPES = {
    "lorcana": {"foil": ["Cold Foil"]},
    "disneylorcana": {"foil": ["Cold Foil"]},
    "lorcanatcg": {"foil": ["Cold Foil"]},
    "dragonball": {"foil": ["Holofoil"]},
    "dragonballsuperfusionworld": {"foil": ["Holofoil"]},
    "dragonballfusionworld": {"foil": ["Holofoil"]},
    "fusionworld": {"foil": ["Holofoil"]},
    "fleshandblood": {
        "normal": ["Normal", "Unlimited Edition Normal"],
        "nonfoil": ["Normal", "Unlimited Edition Normal"],
        "non-foil": ["Normal", "Unlimited Edition Normal"],
        "regular": ["Normal", "Unlimited Edition Normal"],
        "unlimited": ["Unlimited Edition Normal"],
        "1st edition": ["1st Edition Normal"],
        "first edition": ["1st Edition Normal"],
        "foil": ["Rainbow Foil", "Unlimited Edition Rainbow Foil"],
        "rainbow foil": ["Rainbow Foil", "Unlimited Edition Rainbow Foil"],
        "cold foil": ["Cold Foil", "Unlimited Edition Cold Foil"],
    },
    "fleshblood": {}, "fab": {},
}
GAME_FINISH_SUBTYPES["fleshblood"] = GAME_FINISH_SUBTYPES["fleshandblood"]
GAME_FINISH_SUBTYPES["fab"] = GAME_FINISH_SUBTYPES["fleshandblood"]


def finish_subtypes(game, finish):
    """Exact feed subType candidates for a scan finish word, or None."""
    finish = str(finish or "").strip().lower()
    game = _norm(game)
    if finish in GAME_FINISH_SUBTYPES.get(game, {}):
        return GAME_FINISH_SUBTYPES[game][finish]
    if finish in FINISH_SUBTYPES:
        return FINISH_SUBTYPES[finish]
    # Accept an exact feed subTypeName typed/sent as-is (case-insensitive
    # matching happens against the feed rows); still no substitution.
    if finish:
        return [str(finish).strip().title()]
    return None


NEAR_MINT = {"", "near mint", "nm", "mint", "near-mint"}

YGO_EDITIONS = ("Unlimited", "Limited", "1st Edition", "Normal")

def _ygo_generic(game, finish_in):
    """Yu-Gi-Oh feed finishes are editions (Unlimited/Limited/1st
    Edition), never 'Normal'. A generic Normal/blank request means
    edition unspecified: identity/photo verify by exact number, price
    only when exactly one edition exists - never guess an edition."""
    return _norm(game) == "yugioh" and str(finish_in or "").strip().lower() in (
        "", "normal", "nonfoil", "non-foil", "regular")


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _num_norm(s):
    """Collector numbers compare letters+numbers, leading zeros ignored."""
    parts = re.split(r"[^a-z0-9]+", str(s or "").lower())
    return "/".join(str(int(p)) if p.isdigit() else p for p in parts if p)


_DB_INIT=set(); _DB_INIT_LOCK=threading.Lock()
def _db(path):
    # Schema DDL + commit on EVERY lookup (16 parallel) churned the
    # shared DB write lock and could stall the chunk. Init once.
    c = sqlite3.connect(path, timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    if path in _DB_INIT: return c
    with _DB_INIT_LOCK:
        if path in _DB_INIT: return c
        _db_init(c); _DB_INIT.add(path); return c

def _db_init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS price_cache(
      cache_key TEXT PRIMARY KEY, game TEXT, name TEXT, set_code TEXT,
      set_name TEXT, number TEXT, finish TEXT, condition TEXT,
      market_price REAL, low_price REAL, mid_price REAL, product_id INTEGER,
      sub_type TEXT, source TEXT, source_url TEXT, feed_updated TEXT,
      collected_at REAL, image_url TEXT, image_rights TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS tcgcsv_feed_cache(
      cache_key TEXT PRIMARY KEY, data TEXT, feed_updated TEXT, fetched_at REAL)""")
    cols = [r[1] for r in c.execute("PRAGMA table_info(price_cache)")]
    for col, typ in (("image_url","TEXT"),("image_rights","TEXT"),
                     ("owned","INTEGER DEFAULT 0"),("listed","INTEGER DEFAULT 0"),
                     ("category_id","INTEGER"),("group_id","INTEGER"),
                     ("refresh_policy","TEXT")):
        if col not in cols:
            c.execute(f"ALTER TABLE price_cache ADD COLUMN {col} {typ}")
    c.execute("""CREATE TABLE IF NOT EXISTS price_refresh_queue(
      cache_key TEXT PRIMARY KEY, due_at REAL, priority INTEGER,
      category_id INTEGER, group_id INTEGER, status TEXT DEFAULT 'pending',
      created_at REAL)""")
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


_FEED_MEM={};_FEED_MEM_LOCK=threading.Lock()
def _feed_mem(key,row):
    # Parsed-feed memory cache: set jobs look up hundreds of cards in
    # the same set; re-parsing the whole products/prices JSON from
    # SQLite per card was the 285/min bottleneck (2026-12-22).
    sig=(row["fetched_at"],row["feed_updated"],len(row["data"]))
    with _FEED_MEM_LOCK:
        hit=_FEED_MEM.get(key)
        if hit and hit[0]==sig:return hit[1]
    data=json.loads(row["data"])
    with _FEED_MEM_LOCK:
        if len(_FEED_MEM)>64:_FEED_MEM.clear()
        _FEED_MEM[key]=(sig,data)
    return data

_FEED_LOCKS={}; _FEED_LOCKS_GUARD=threading.Lock()
def _feed_lock(key):
    with _FEED_LOCKS_GUARD:
        return _FEED_LOCKS.setdefault(key,threading.Lock())

def _feed_json(c, key, url, opener=None, now=None):
    # Single-flight: 16 threads missing the same set cache used to all
    # fetch + insert the same big feed JSON at once (DB write pile-up).
    with _feed_lock(key):
        return _feed_json_locked(c,key,url,opener,now)

def _feed_json_locked(c, key, url, opener=None, now=None):
    """Daily-feed cache: reuse <24h with zero requests. Older: check
    last-updated.txt first; unchanged feed = reuse, no re-download."""
    now = now or time.time()
    row = c.execute("SELECT * FROM tcgcsv_feed_cache WHERE cache_key=?",
                    (key,)).fetchone()
    if row and now - row["fetched_at"] < FEED_CACHE_S:
        return _feed_mem(key,row), row["feed_updated"]
    feed_updated = _fetch(f"{BASE}/last-updated.txt", opener).decode().strip()
    if row and row["feed_updated"] == feed_updated:
        c.execute("UPDATE tcgcsv_feed_cache SET fetched_at=? WHERE cache_key=?",
                  (now, key)); c.commit()
        return _feed_mem(key,row), feed_updated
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


def _price_date(collected_at):
    try:
        return datetime.datetime.fromtimestamp(
            collected_at, datetime.timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return ""


def _result(row, cached, stale=False, now=None, policy=None):
    # V0.5.22: stale is a fact about the price's age, not just about a
    # failed refresh. Past its refresh window (or, manual-only, past
    # 7 days) the price is flagged stale and its ORIGINAL collected
    # date is preserved - a failed/manual refresh never re-dates it.
    now = now or time.time()
    collected = row["collected_at"] or 0
    age_s = max(0, now - collected)
    window = refresh_window(policy)
    stale = bool(stale or age_s > (window if window else 7 * 86400))
    return {"found": True, "cached": cached, "stale": stale,
            "market_price": row["market_price"], "low_price": row["low_price"],
            "mid_price": row["mid_price"], "currency": "USD",
            "product_id": row["product_id"], "sub_type": row["sub_type"],
            "finish": row["finish"], "condition": row["condition"],
            "condition_basis": "TCGplayer market price is not condition-specific; "
                               "it centers roughly on Near Mint/Lightly Played. "
                               "Shown for Near Mint only.",
            "source": row["source"], "source_url": row["source_url"],
            "product_page_url": row["source_url"],
            "original_image_url": row.get("image_url", "") if isinstance(row, dict) else "",
            "image_rights": (row.get("image_rights", "") if isinstance(row, dict) else "") or
                "TCGCSV imageUrl reference only - rights not verified for "
                "download/store/display; verify before display",
            "feed_updated": row["feed_updated"],
            "price_as_of": row["feed_updated"],
            "collected_at": collected,
            "price_collected_at": collected,
            "price_collected_date": _price_date(collected),
            "age_days": round(age_s / 86400, 2),
            "price_age": age_label(collected, now),
            "price_age_hours": round(age_s / 3600, 2),
            "refresh_policy": policy or DEFAULT_REFRESH_POLICY,
            "refresh_due_at": (collected + window if window else None),
            "listing_price_action": "none - refreshed market prices never "
                                    "auto-revise live listing prices",
            **({"note": "Price is stale: collected " + _price_date(collected) +
                        " (" + age_label(collected, now) + " ago), past its "
                        "refresh window - last known price kept with its "
                        "original date, verify before listing."}
               if stale else {}),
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
    subtypes = finish_subtypes(game, finish_in)
    if subtypes is None:
        return _manual(f"Unknown finish '{payload.get('finish')}'. "
                       "No substitute finish used; manual review.")
    if not (name and number and (set_code or set_name or payload.get("group_id"))):
        return _manual("Pricing needs exact name, set, and collector number. "
                       "Nothing guessed; manual review.")
    policy = str(payload.get("price_refresh") or DEFAULT_REFRESH_POLICY).lower()
    if policy not in REFRESH_POLICIES:
        policy = DEFAULT_REFRESH_POLICY
    window = refresh_window(policy)
    condition = "Near Mint"
    key = "|".join([game, _norm(set_code or set_name), _num_norm(number),
                    _norm(subtypes[0]), _norm(name), _norm(condition)])
    c = _db(db_path)
    try:
        row = c.execute("SELECT * FROM price_cache WHERE cache_key=?",
                        (key,)).fetchone()
        if row and (window is None or now - row["collected_at"] <= window):
            # inside refresh window (or manual-only): reuse, no fetch.
            # Owned/listed flags still update for refresh priority.
            c.execute("UPDATE price_cache SET owned=?, listed=?, refresh_policy=? "
                      "WHERE cache_key=?",
                      (1 if payload.get("owned") else row["owned"],
                       1 if payload.get("listed") else row["listed"], policy, key))
            c.commit()
            return _result(dict(row), cached=True, now=now, policy=policy)
        try:
            fresh = _fetch_price(c, payload, game, name, set_code, set_name,
                                 number, subtypes, condition, key, opener, now)
        except Exception as e:
            if row:  # refresh failed: old price, plainly flagged stale
                return _result(dict(row), cached=True, stale=True, now=now, policy=policy)
            return _manual(f"TCGCSV lookup failed ({e}). Manual review; "
                           "nothing invented.")
        if fresh.get("found"):
            return fresh
        if row:
            return _result(dict(row), cached=True, stale=True, now=now, policy=policy)
        return fresh
    finally:
        c.close()


def _clean_card_name(name):
    """Feed names often repeat the number: 'Charizard ex - 125/197',
    'Monkey.D.Luffy (003)'. Strip only that redundant numeric suffix,
    identically for every game. Variant words (Parallel, SP, Marvel)
    are kept - they are different printings."""
    n = str(name or "").strip()
    n = re.sub(r"\s+-\s+[^\-]*\d[^\-]*$", "", n).strip()
    n = re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", n).strip()
    # Yu-Gi-Oh promo rarity suffix: 'Trishula ... (UTR)' - rarity token,
    # not part of the card name. Short all-caps parenthetical only;
    # variant words (Parallel/SP) outside parens are kept.
    n = re.sub(r"\s*\([A-Z]{1,4}\)\s*$", "", n).strip()
    return n


def _number_match(feed_number, requested):
    """Exact collector number, identically for every game. Feed numbers
    sometimes append the rarity ('BT1-001 R', 'SPY/S106-E079 RR'); that
    trailing rarity token is not part of the number. Nothing else is
    forgiven - a different number never matches."""
    feed, req = _num_norm(feed_number), _num_norm(requested)
    if feed == req:
        return True
    parts = feed.split("/")
    if len(parts) > 1 and parts[-1].isalpha() and len(parts[-1]) <= 3:
        return "/".join(parts[:-1]) == req
    return False


def _exact_products(products, name, number, game):
    """Exact product match, identical verification for every game
    (name + collector number). Only search ORDER differs: Yu-Gi-Oh is
    number-first (exact printed number identifies the reprint), then
    title; every other game is title-first, then number."""
    def ext_of(prod):
        return {e.get("name"): e.get("value")
                for e in prod.get("extendedData") or []}
    pairs = [(prod, ext_of(prod)) for prod in products]
    # A raw exact feed name+number always wins (e.g. One Piece
    # 'Monkey.D.Luffy (003)' vs its Parallel printing).
    raw = [(prod, ext) for prod, ext in pairs
           if _norm(prod.get("name")) == _norm(name)
           and _num_norm(ext.get("Number")) == _num_norm(number)]
    if raw:
        return raw
    if _norm(game) == "yugioh":
        pool = [(prod, ext) for prod, ext in pairs
                if _number_match(ext.get("Number"), number)]
        return [(prod, ext) for prod, ext in pool
                if _norm(_clean_card_name(prod.get("name")))
                == _norm(_clean_card_name(name))]
    pool = [(prod, ext) for prod, ext in pairs
            if _norm(_clean_card_name(prod.get("name")))
            == _norm(_clean_card_name(name))]
    return [(prod, ext) for prod, ext in pool
            if _number_match(ext.get("Number"), number)]

def _match_group(groups, set_code, set_name, group_id=None):
    """Exact set match. CardFlow catalog jobs historically put the full
    set NAME in set_code (e.g. '30th Anniversary Edition'), so a value
    may match either the abbreviation or the full group name. A known
    TCGCSV group_id (sent by CardFlow catalog jobs) wins directly."""
    if group_id not in (None, ""):
        hit=[g for g in groups if str(g.get("groupId"))==str(group_id)]
        if hit: return hit
    wanted={_norm(x) for x in (set_code,set_name) if str(x or "").strip()}
    return [g for g in groups if wanted & {_norm(g.get("abbreviation")),_norm(g.get("name"))}]


def lookup_identity(payload, db_path, opener=None, now=None):
    """Primary catalog identity from the TCGCSV feed: exact game category ->
    set (code or exact name) -> product by exact name + collector number.
    Same exactness rules as pricing; condition does not affect identity.
    Finish is verified against the product's price subTypes when present.
    Returns {found, name, set, set_code, number, finish, rarity, image_url,
    source_url, product_id, feed_updated, ...} or a manual-review dict.
    Ambiguous/missing = manual review, nothing invented/substituted."""
    now = now or time.time()
    game = _norm(payload.get("game"))
    name = str(payload.get("name", "")).strip()
    set_code = str(payload.get("set_code") or "").strip()
    set_name = str(payload.get("set_name") or payload.get("set") or "").strip()
    number = str(payload.get("number", "")).strip()
    finish_in = str(payload.get("finish", "")).strip().lower()
    if game not in CATEGORIES:
        return _manual(f"No TCGCSV category mapped for game "
                       f"'{payload.get('game')}'. Manual review; nothing invented.")
    if not (name and number and (set_code or set_name or payload.get("group_id"))):
        return _manual("Identity needs exact name, set, and collector number. "
                       "Nothing guessed; manual review.")
    subtypes = finish_subtypes(game, finish_in) if finish_in else None
    if finish_in and subtypes is None:
        return _manual(f"Unknown finish '{payload.get('finish')}'. "
                       "No substitute finish used; manual review.")
    cat = CATEGORIES[game]
    c = _db(db_path)
    try:
        groups, feed_updated = _feed_json(
            c, f"groups:{cat}", f"{BASE}/tcgplayer/{cat}/groups", opener, now)
        matches = _match_group(groups, set_code, set_name, payload.get('group_id'))
        if not matches:
            return _manual(f"Set '{set_code or set_name}' not found in TCGCSV "
                           "for this game. Manual review; nothing invented.")
        if len(matches) > 1:
            return _manual(f"Set '{set_code or set_name}' matches "
                           f"{len(matches)} TCGCSV sets - ambiguous. "
                           "Manual review; no set guessed.")
        group = matches[0]
        products, feed_updated = _feed_json(
            c, f"products:{cat}:{group['groupId']}",
            f"{BASE}/tcgplayer/{cat}/{group['groupId']}/products", opener, now)
        exact = _exact_products(products, name, number, game)
        if not exact:
            return _manual(f"'{name}' #{number} not found in TCGCSV set "
                           f"'{group['name']}'. Manual review; nothing invented.")
        if len(exact) > 1:
            return _manual(f"'{name}' #{number} matches {len(exact)} TCGCSV "
                           "products in this set - ambiguous printing. "
                           "Manual review; nothing guessed.")
        product, ext = exact[0]
        finish = ""
        editions = []
        if subtypes or _ygo_generic(game, finish_in):
            prices, feed_updated = _feed_json(
                c, f"prices:{cat}:{group['groupId']}",
                f"{BASE}/tcgplayer/{cat}/{group['groupId']}/prices", opener, now)
            avail = [r.get("subTypeName") for r in prices
                     if r.get("productId") == product["productId"]]
            editions = sorted({st for st in avail if st})
            if _ygo_generic(game, finish_in):
                # Exact number verified identity; edition unspecified.
                finish = editions[0] if len(editions) == 1 else ""
            else:
                avail_by_norm = {_norm(st): st for st in avail if st}
                hit = [avail_by_norm[_norm(st)] for st in subtypes
                       if _norm(st) in avail_by_norm]
                if avail and not hit:
                    return _manual(f"'{name}' #{number} has no '{subtypes[0]}' "
                                   f"finish in TCGCSV (available: "
                                   f"{', '.join(editions)}). "
                                   "No substitute finish used; manual review.")
                finish = hit[0] if hit else ""
        return {"found": True, "manual_review": False,
                "game": payload.get("game"), "name": product["name"],
                "set": group["name"],
                "set_code": group.get("abbreviation") or set_code,
                "number": str(ext.get("Number") or number),
                "finish": finish, "editions": editions,
                "rarity": ext.get("Rarity", "") or "",
                "product_id": product["productId"],
                "category_id": cat, "group_id": group["groupId"],
                "source": "TCGCSV (authorized feed)",
                "source_url": product.get("url", ""),
                "product_page_url": product.get("url", ""),
                "image_url": product.get("imageUrl", ""),
                "original_image_url": product.get("imageUrl", ""),
                "image_rights": "TCGCSV imageUrl reference only - rights not "
                                "verified for download/store/display; "
                                "verify before display",
                "feed_updated": feed_updated, "collected_at": now,
                "confidence": 1.0}
    except Exception as e:
        return _manual(f"TCGCSV identity lookup failed ({e}). Manual review; "
                       "nothing invented.")
    finally:
        c.close()


def _fetch_price(c, payload, game, name, set_code, set_name, number,
                 subtypes, condition, key, opener, now):
    cat = CATEGORIES[game]
    groups, feed_updated = _feed_json(
        c, f"groups:{cat}", f"{BASE}/tcgplayer/{cat}/groups", opener, now)
    matches = _match_group(groups, set_code, set_name, payload.get('group_id'))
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
    exact = [prod for prod, _ext in _exact_products(products, name, number, game)]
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
    if _ygo_generic(game, payload.get("finish")):
        subtypes = list(YGO_EDITIONS)
    wanted = {_norm(st): i for i, st in enumerate(subtypes)}
    rows = [r for r in prices if r.get("productId") == product["productId"]
            and _norm(r.get("subTypeName")) in wanted]
    if _ygo_generic(game, payload.get("finish")):
        eds = sorted({r.get("subTypeName") for r in rows if r.get("subTypeName")})
        if len(eds) > 1:
            return _manual(f"'{name}' #{number} has {len(eds)} editions "
                           f"({', '.join(eds)}) and no edition was "
                           "specified - price needs a human check, "
                           "identity/photo still verified.")
    rows.sort(key=lambda r: wanted[_norm(r.get("subTypeName"))])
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
           "collected_at": now, "owned": 1 if payload.get("owned") else 0,
           "listed": 1 if payload.get("listed") else 0,
           "category_id": cat, "group_id": group["groupId"],
           "refresh_policy": str(payload.get("price_refresh") or DEFAULT_REFRESH_POLICY).lower(),
           "image_url": product.get("imageUrl", ""),
           "image_rights": "TCGCSV imageUrl reference only - rights not "
                           "verified for download/store/display; verify before display"}
    cols = [r[1] for r in c.execute("PRAGMA table_info(price_cache)")]
    use = [k for k in rec if k in cols]
    c.execute(f"INSERT OR REPLACE INTO price_cache({','.join(use)}) VALUES "
              f"({','.join(':'+k for k in use)})", rec); c.commit()
    return _result(rec, cached=False, now=now, policy=rec.get("refresh_policy"))


def plan_refresh_jobs(db_path, now=None, spread_hours=24, policy=None):
    """Queue due price refreshes distributed over time, owned/listed first.

    Bulk-first: jobs are grouped by (category, group) so one bulk feed file
    refreshes every due card in that set - no per-card catalog re-download.
    Manual-only policy queues nothing. Returns the planned jobs."""
    now = now or time.time()
    c = _db(db_path)
    try:
        rows = [dict(r) for r in c.execute("SELECT * FROM price_cache")]
        due = []
        for r in rows:
            pol = policy or r.get("refresh_policy") or DEFAULT_REFRESH_POLICY
            win = refresh_window(pol)
            if win is None:
                continue
            if now - r["collected_at"] >= win:
                # priority: listed+owned 0, listed 1, owned 2, other 3
                pri = (0 if r.get("listed") and r.get("owned") else
                       1 if r.get("listed") else 2 if r.get("owned") else 3)
                due.append((pri, r["collected_at"], r))
        due.sort(key=lambda t: (t[0], t[1]))
        # distribute evenly across the spread window; bulk groups share a slot
        groups = {}
        for pri, _, r in due:
            groups.setdefault((r.get("category_id"), r.get("group_id")), []).append((pri, r))
        ordered = sorted(groups.items(), key=lambda kv: min(p for p, _ in kv[1]))
        jobs, n = [], max(1, len(ordered))
        for i, ((cat, grp), items) in enumerate(ordered):
            slot = now + (spread_hours * 3600) * i / n
            for pri, r in items:
                c.execute("INSERT OR REPLACE INTO price_refresh_queue VALUES "
                          "(?,?,?,?,?,'pending',?)",
                          (r["cache_key"], slot, pri, cat, grp, now))
                jobs.append({"cache_key": r["cache_key"], "name": r["name"],
                             "due_at": slot, "priority": pri,
                             "category_id": cat, "group_id": grp,
                             "bulk_group": f"{cat}:{grp}"})
        c.commit()
        return jobs
    finally:
        c.close()


def due_refresh_jobs(db_path, now=None, max_per_minute=30):
    """Jobs due now, rate-limited: at most max_per_minute handed out, so
    refresh traffic stays spread out and inside source rate limits
    (TCGCSV also enforces 100ms between requests in _fetch)."""
    now = now or time.time()
    c = _db(db_path)
    try:
        rows = c.execute(
            "SELECT * FROM price_refresh_queue WHERE status='pending' "
            "AND due_at<=? ORDER BY priority, due_at LIMIT ?",
            (now, max(0, int(max_per_minute)))).fetchall()
        return [dict(r) for r in rows]
    finally:
        c.close()
