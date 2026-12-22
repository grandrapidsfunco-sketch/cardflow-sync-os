#!/usr/bin/env python3
"""V0.3.1 research framework tests: plugin swap, multi-source compare/
conflict, cache reuse, manual-review path, disabled stubs, exact verify.
No network (fake modules + recorded Scryfall fixture)."""
import io, json, os, sqlite3, sys, tempfile, time, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from research import (ResearchEngine, SourceModule, Candidate, default_engine,
                      default_modules)
from research.base import SourceBlocked

REQ = {"game": "Magic", "name": "Lightning Bolt", "set_code": "M10",
       "number": "146", "finish": "nonfoil"}


def cand(source, rarity="common", conf=0.9, **kw):
    d = dict(source=source, game="Magic", name="Lightning Bolt", set_code="M10",
             set_name="Magic 2010", number="146", finish="nonfoil",
             rarity=rarity, permissions=f"{source} permitted use",
             confidence=conf, collected_at=time.time())
    d.update(kw); return Candidate(**d)


class Fake(SourceModule):
    status = "enabled"; games = ("magic",); permitted_use = "test only"
    def __init__(self, name, priority, result):
        self.name, self.priority, self.result, self.calls = name, priority, result, 0
    def lookup(self, request):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return list(self.result)


def fresh():
    return os.path.join(tempfile.mkdtemp(), "t.db")

# 1. Plugin swap + priority: engine works with any modules, tried in order
db = fresh()
a = Fake("SourceA", 20, [cand("SourceA")]); b = Fake("SourceB", 10, [])
r = ResearchEngine([a, b], db).research(REQ)
assert r["found"] and r["source"] == "SourceA" and r["sources_tried"] == ["SourceB", "SourceA"], r
assert r["permissions"] and r["collected_at"]

# 2. Cache reuse: second research = no module calls at all
r2 = ResearchEngine([a, b], db).research(REQ)
assert r2["found"] and r2["cached"] and a.calls == 1 and b.calls == 1, r2

# 3. Multi-source agree + conflict flagged (rarity differs), best confidence wins
db = fresh()
a = Fake("SourceA", 10, [cand("SourceA", rarity="common", conf=0.95)])
b = Fake("SourceB", 20, [cand("SourceB", rarity="mythic", conf=0.8)])
r = ResearchEngine([a, b], db).research(REQ)
assert r["found"] and r["rarity"] == "common" and r["conflicts_flagged"] == ["rarity"], r
assert set(r["sources_agreeing"]) == {"SourceA", "SourceB"}
rows = sqlite3.connect(db).execute("SELECT field FROM research_conflicts").fetchall()
assert rows == [("rarity",)], rows

# 4. Exact-printing verification: wrong number/finish/name candidates rejected
db = fresh()
bad = Fake("Bad", 10, [cand("Bad", number="147"), cand("Bad", finish="foil"),
                       cand("Bad", name="Counterspell")])
r = ResearchEngine([bad], db).research(REQ)
assert not r["found"] and r["manual_review"] and "Rejected non-exact" in r["note"], r

# 5. Manual review: no enabled source for game -> flagged + queued, nothing invented
db = fresh()
r = default_engine(db).research({"game": "Pokemon", "name": "Pikachu",
                                 "number": "049/198", "finish": "nonfoil"})
assert not r["found"] and r["manual_review"] and "manual review" in r["note"], r
assert "TCGdex (terms-check-required)" in r["note"] and "Web search" in r["note"], r
n = sqlite3.connect(db).execute("SELECT COUNT(*) FROM manual_review").fetchone()[0]
assert n == 1

# 6. Blocked source (e.g. 429/CAPTCHA): reported, never bypassed, manual review
db = fresh()
blk = Fake("Blocked", 10, SourceBlocked("rate limit 429"))
r = ResearchEngine([blk], db).research(REQ)
assert not r["found"] and r["manual_review"] and "429" in r["note"], r

# 7. Registry shape: Scryfall enabled; stubs present, not enabled, never fetch
mods = {m.name: m for m in default_modules(fresh())}
assert mods["Scryfall API"].status == "enabled"
assert mods["TCGCSV (authorized feed)"].status == "enabled"  # Phase 4 pricing
for name in ("TCGdex", "YGOPRODeck", "Web search (supported tools)"):
    assert mods[name].status != "enabled" and mods[name].permitted_use, name

# 8. Scryfall module through engine, recorded fixture, then cache-first
FIX = json.load(open(os.path.join(os.path.dirname(__file__),
                                  "fixtures", "scryfall_m10_146.json")))
calls = []
class Resp:
    def read(self): return json.dumps(FIX).encode()
    def __enter__(self): return self
    def __exit__(self, *a): pass
def opener(req, timeout=15):
    calls.append(req); return Resp()
db = fresh()
eng = default_engine(db, opener=opener)
r = eng.research(REQ)
assert r["found"] and r["source"] == "Scryfall API" and r["set"] == "Magic 2010", r
assert "URL reference only" in r["image_rights"] and r["permissions"]
n = len(calls)
r = eng.research(REQ)
assert r["cached"] and len(calls) == n, "cache-first: no repeat search"

print("test_research: ALL PASS")
