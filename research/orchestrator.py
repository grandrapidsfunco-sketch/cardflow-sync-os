"""Orchestrator: IDENTICAL pipeline for every top-ten game (Dustin
2026-12-22): cache -> TCGCSV primary identity+price -> that game's
gap-fill source (terms-gated) -> manual review. Magic is not checked
differently than Yu-Gi-Oh or any other game: if the primary verifies the
exact printing, no extra game-specific check runs. Only exception:
Yu-Gi-Oh search priority is exact printed number first, then title
(number identifies the reprint) -- same verification, different order.
Compare candidates,
verify exact printing (name/set/number/finish), flag conflicts, save with
source/date/permissions, manual-review flag when no permitted source answers.
"""
import json, re, sqlite3, threading, time
from .base import norm, ResearchRequest, SourceBlocked, SourceNotEnabled
from .images import pick_image_ref, empty_image_ref, check_image_link

COMPARE_FIELDS = ("name", "set_code", "set_name", "number", "finish", "rarity")


_DB_INIT=set(); _DB_INIT_LOCK=threading.Lock()
def _db(path):
    c = sqlite3.connect(path, timeout=30); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=30000")
    if path in _DB_INIT: return c
    with _DB_INIT_LOCK:
        if path in _DB_INIT: return c
        _db_init(c); _DB_INIT.add(path); return c

def _db_init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS research_cache(
      cache_key TEXT PRIMARY KEY, candidate TEXT, source TEXT,
      permissions TEXT, collected_at REAL, verified_at REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS research_conflicts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, cache_key TEXT,
      field TEXT, values_json TEXT, sources TEXT, status TEXT DEFAULT 'open')""")
    c.execute("""CREATE TABLE IF NOT EXISTS manual_review(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, request TEXT,
      reason TEXT, status TEXT DEFAULT 'open')""")
    c.commit(); return c


_FINISH_ALIASES = {"normal": "nonfoil", "regular": "nonfoil",
                   "holo": "holofoil",
                   "reverseholo": "reverseholofoil", "etched": "etchedfoil"}


def _finish_norm(f):
    n = norm(f)
    return _FINISH_ALIASES.get(n, n)


def _clean_name(n):
    n = re.sub(r"\s+-\s+[^\-]*\d[^\-]*$", "", str(n or "")).strip()
    n = re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", n).strip()
    return re.sub(r"\s*\([A-Z]{1,4}\)\s*$", "", n).strip()

def verify(request, cand):
    """Exact-printing check. Returns list of mismatch reasons ([] = exact)."""
    bad = []
    if norm(_clean_name(cand.name)) != norm(_clean_name(request.name)):
        bad.append(f"name '{cand.name}' != '{request.name}'")
    # Set may arrive as code OR full name (catalog jobs used the name):
    # exact if candidate code/name matches either requested value.
    wanted={norm(x) for x in (request.set_code,request.set_name) if norm(x)}
    have={norm(x) for x in (cand.set_code,cand.set_name) if norm(x)}
    if wanted and have and not (wanted & have):
        bad.append(f"set '{cand.set_code or cand.set_name}' != '{request.set_code or request.set_name}'")
    if request.number and norm(cand.number) != norm(request.number):
        bad.append(f"number '{cand.number}' != '{request.number}'")
    ygo_generic = norm(request.game) == "yugioh" and \
        str(request.finish or "").strip().lower() in ("", "normal", "nonfoil", "non-foil", "regular")
    if request.finish and cand.finish and not ygo_generic and \
            _finish_norm(cand.finish) != _finish_norm(request.finish):
        bad.append(f"finish '{cand.finish}' != '{request.finish}'")
    return bad


class ResearchEngine:
    def __init__(self, modules, db_path):
        self.modules = sorted(modules, key=lambda m: m.priority)
        self.db_path = db_path

    def describe_sources(self):
        return [m.describe() for m in self.modules]

    def research(self, payload, _bypass_cache=False):
        req = payload if isinstance(payload, ResearchRequest) else ResearchRequest.from_payload(payload)
        key = "v2|" + req.cache_key()  # v2: TCGCSV-primary priority
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT * FROM research_cache WHERE cache_key=?", (key,)).fetchone()
            if row and not _bypass_cache:  # verified before: reuse, no repeat search
                cand = json.loads(row["candidate"])
                ref = cand.get("image_ref", {})
                if not ref.get("image_verified") and \
                        time.time() - ref.get("image_attempted_at", 0) > 7 * 86400:
                    # every record attempts an image; a missing/broken image is
                    # retried after 7 days, not on every lookup (no repeat search)
                    fresh = self.research(req, _bypass_cache=True)
                    if fresh.get("found"):
                        return fresh
                return self._result(req, cand, cached=True, sources_tried=[])
            tried, blocked, pending, exact, rejected = [], [], [], [], []
            primary_priority = min(
                (m.priority for m in self.modules
                 if m.supports(req) and m.status == "enabled"), default=None)
            for m in self.modules:
                if exact and primary_priority is not None and \
                        m.priority > primary_priority and \
                        any(cd.image_url for cd, _ in exact):
                    # Primary verified identity (+image ref): identical stop
                    # for every game, no extra game-specific check. A missing
                    # image is a gap, so gap-fill still runs - same for all.
                    break
                if not m.supports(req):
                    continue
                if m.status != "enabled":
                    pending.append(f"{m.name} ({m.status})"); continue
                tried.append(m.name)
                try:
                    candidates = m.lookup(req) or []
                except (SourceBlocked, SourceNotEnabled) as e:
                    blocked.append(f"{m.name}: {e}"); continue
                except Exception as e:  # source failure never crashes research
                    blocked.append(f"{m.name}: {e}"); continue
                for cand in candidates:
                    bad = verify(req, cand)
                    (rejected if bad else exact).append((cand, bad))
            if not exact:
                reason = ("Could not verify this exact card yet - needs a human check. "
                          + ("Extra source unavailable: " + "; ".join(blocked) + ". " if blocked else "")
                          + ("Awaiting terms check/config: " + "; ".join(pending) + ". " if pending else "")
                          + ("Rejected non-exact candidates: " +
                             "; ".join(f"{cd.source} ({', '.join(b)})" for cd, b in rejected) + ". "
                             if rejected else "")
                          + "Flagged for manual review; nothing invented.")
                c.execute("INSERT INTO manual_review(ts,request,reason) VALUES(?,?,?)",
                          (time.time(), json.dumps(req.__dict__), reason)); c.commit()
                return {"found": False, "simulated": False, "manual_review": True,
                        "game": req.game, "name": req.name, "confidence": 0,
                        "sources_tried": tried, "note": reason,
                        **empty_image_ref(status="missing",
                            note="No verified catalog record, so no image "
                                 "reference saved. Flagged for manual review."),
                        "product_page_url": "",
                        "collected_at": time.time()}
            # Primary source wins (TCGCSV identity+price, Dustin 2026-12-22);
            # gap-fill sources only run when primary cannot verify.
            exact.sort(key=lambda cb: (cb[0].priority, -cb[0].confidence, cb[0].source))
            best = exact[0][0]
            conflicts = []
            for f in COMPARE_FIELDS:
                vals = {norm(getattr(cd, f)): getattr(cd, f) for cd, _ in exact if getattr(cd, f)}
                if len(vals) > 1:
                    conflicts.append(f)
                    c.execute("INSERT INTO research_conflicts(ts,cache_key,field,values_json,sources)"
                              " VALUES(?,?,?,?,?)",
                              (time.time(), key, f, json.dumps(list(vals.values())),
                               ", ".join(cd.source for cd, _ in exact)))
            cand = best.to_dict()
            cand["image_ref"] = pick_image_ref(req, [cd for cd, _ in exact])
            c.execute("INSERT OR REPLACE INTO research_cache VALUES(?,?,?,?,?,?)",
                      (key, json.dumps(cand), best.source, best.permissions,
                       best.collected_at or time.time(), time.time())); c.commit()
            return self._result(req, cand, cached=False, sources_tried=tried,
                                conflicts=conflicts,
                                sources_agreeing=[cd.source for cd, _ in exact])
        finally:
            c.close()

    def check_and_recover_image(self, payload, opener=None):
        """Broken-link check on the saved verified image reference. Broken =
        re-research permitted sources for a replacement; never keep a broken
        URL marked verified, never substitute a wrong-card image."""
        req = payload if isinstance(payload, ResearchRequest) else ResearchRequest.from_payload(payload)
        current = self.research(req)
        ref = {k: current.get(k) for k in
               ("original_image_url", "image_verified", "image_status")}
        if not current.get("found"):
            return {**current, "image_check": "no catalog record to check"}
        if not ref["original_image_url"]:
            fresh = self.research(req, _bypass_cache=True)
            return {**fresh, "image_check": "image was missing; re-researched"}
        ok, note = check_image_link(ref["original_image_url"], opener=opener)
        if ok:
            return {**current, "image_check": f"link ok ({note})",
                    "image_last_checked": time.time()}
        fresh = self.research(req, _bypass_cache=True)
        new_url = fresh.get("original_image_url", "")
        if fresh.get("found") and new_url and new_url != ref["original_image_url"]:
            return {**fresh, "image_check": f"old link broken ({note}); "
                                            "recovered a new verified image reference"}
        # no replacement: mark broken in cache so it is not reused as verified
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT candidate FROM research_cache WHERE cache_key=?",
                            ("v2|" + req.cache_key(),)).fetchone()
            if row:
                cand = json.loads(row["candidate"])
                cand["image_ref"] = {**empty_image_ref(
                    status="broken",
                    note=f"Saved image link broken ({note}); recovery found no "
                         "permitted replacement yet. Flagged for manual review."),
                    "image_last_checked": time.time()}
                c.execute("UPDATE research_cache SET candidate=? WHERE cache_key=?",
                          (json.dumps(cand), "v2|" + req.cache_key())); c.commit()
                return {**self._result(req, cand, cached=True, sources_tried=[]),
                        "manual_review": True,
                        "image_check": f"link broken ({note}); no replacement found"}
        finally:
            c.close()
        return {**current, "image_check": f"link broken ({note})"}

    @staticmethod
    def _result(req, cand, cached, sources_tried, conflicts=None, sources_agreeing=None):
        return {"found": True, "simulated": False, "cached": cached,
                "game": cand.get("game") or req.game, "name": cand["name"],
                "set": cand.get("set_name", ""), "set_code": cand.get("set_code", ""),
                "number": cand.get("number", ""), "finish": cand.get("finish", ""),
                "rarity": cand.get("rarity", ""),
                # image reference returned to CardFlow, separate from product page
                **(cand.get("image_ref") or empty_image_ref()),
                "image_url": (cand.get("image_ref") or {}).get("original_image_url", ""),
                "source": cand["source"], "source_url": cand.get("source_url", ""),
                "product_page_url": cand.get("source_url", ""),
                "permissions": cand.get("permissions", ""),
                "confidence": cand.get("confidence", 0),
                "collected_at": cand.get("collected_at") or time.time(),
                "sources_tried": sources_tried,
                "sources_agreeing": sources_agreeing or [cand["source"]],
                **({"conflicts_flagged": conflicts,
                    "note": "Sources disagree on: " + ", ".join(conflicts) +
                            ". Flagged for review; highest-confidence value shown."}
                   if conflicts else {})}
