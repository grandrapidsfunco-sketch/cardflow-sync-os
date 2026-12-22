"""Orchestrator: cache-first, sources in priority order, compare candidates,
verify exact printing (name/set/number/finish), flag conflicts, save with
source/date/permissions, manual-review flag when no permitted source answers.
"""
import json, sqlite3, time
from .base import norm, ResearchRequest, SourceBlocked, SourceNotEnabled

COMPARE_FIELDS = ("name", "set_code", "set_name", "number", "finish", "rarity")


def _db(path):
    c = sqlite3.connect(path); c.row_factory = sqlite3.Row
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


def verify(request, cand):
    """Exact-printing check. Returns list of mismatch reasons ([] = exact)."""
    bad = []
    if norm(cand.name) != norm(request.name):
        bad.append(f"name '{cand.name}' != '{request.name}'")
    if request.set_code and cand.set_code and norm(cand.set_code) != norm(request.set_code):
        bad.append(f"set '{cand.set_code}' != '{request.set_code}'")
    if request.number and norm(cand.number) != norm(request.number):
        bad.append(f"number '{cand.number}' != '{request.number}'")
    if request.finish and cand.finish and norm(cand.finish) != norm(request.finish):
        bad.append(f"finish '{cand.finish}' != '{request.finish}'")
    return bad


class ResearchEngine:
    def __init__(self, modules, db_path):
        self.modules = sorted(modules, key=lambda m: m.priority)
        self.db_path = db_path

    def describe_sources(self):
        return [m.describe() for m in self.modules]

    def research(self, payload):
        req = payload if isinstance(payload, ResearchRequest) else ResearchRequest.from_payload(payload)
        key = req.cache_key()
        c = _db(self.db_path)
        try:
            row = c.execute("SELECT * FROM research_cache WHERE cache_key=?", (key,)).fetchone()
            if row:  # verified before: reuse, no repeat search
                cand = json.loads(row["candidate"])
                return self._result(req, cand, cached=True, sources_tried=[])
            tried, blocked, pending, exact, rejected = [], [], [], [], []
            for m in self.modules:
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
                reason = ("No permitted source verified this exact printing. "
                          + ("Blocked/unavailable: " + "; ".join(blocked) + ". " if blocked else "")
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
                        "collected_at": time.time()}
            exact.sort(key=lambda cb: (-cb[0].confidence, cb[0].source))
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
            c.execute("INSERT OR REPLACE INTO research_cache VALUES(?,?,?,?,?,?)",
                      (key, json.dumps(cand), best.source, best.permissions,
                       best.collected_at or time.time(), time.time())); c.commit()
            return self._result(req, cand, cached=False, sources_tried=tried,
                                conflicts=conflicts,
                                sources_agreeing=[cd.source for cd, _ in exact])
        finally:
            c.close()

    @staticmethod
    def _result(req, cand, cached, sources_tried, conflicts=None, sources_agreeing=None):
        return {"found": True, "simulated": False, "cached": cached,
                "game": cand.get("game") or req.game, "name": cand["name"],
                "set": cand.get("set_name", ""), "set_code": cand.get("set_code", ""),
                "number": cand.get("number", ""), "finish": cand.get("finish", ""),
                "rarity": cand.get("rarity", ""), "image_url": cand.get("image_url", ""),
                "image_rights": cand.get("image_rights", ""),
                "source": cand["source"], "source_url": cand.get("source_url", ""),
                "permissions": cand.get("permissions", ""),
                "confidence": cand.get("confidence", 0),
                "collected_at": cand.get("collected_at") or time.time(),
                "sources_tried": sources_tried,
                "sources_agreeing": sources_agreeing or [cand["source"]],
                **({"conflicts_flagged": conflicts,
                    "note": "Sources disagree on: " + ", ".join(conflicts) +
                            ". Flagged for review; highest-confidence value shown."}
                   if conflicts else {})}
