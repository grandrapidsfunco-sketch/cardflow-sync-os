#!/usr/bin/env python3
"""Phase 3 tests: recorded Scryfall fixture, no network."""
import io, json, os, sys, tempfile, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import catalog

FIX = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "scryfall_m10_146.json")))
calls = []

class Resp:
    def __init__(self, obj): self.obj = obj
    def read(self): return json.dumps(self.obj).encode()
    def __enter__(self): return self
    def __exit__(self, *a): pass

def opener(req, timeout=15):
    calls.append(req)
    assert req.headers.get("User-agent", "").startswith("CardFlowSyncOS/"), req.headers
    assert "Accept" in req.headers
    if "/cards/m10/146" in req.full_url:
        return Resp(FIX)
    raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, io.BytesIO(b"{}"))

db = os.path.join(tempfile.mkdtemp(), "t.db")
P = {"name": "Lightning Bolt", "set_code": "M10", "number": "146", "finish": "nonfoil"}

r = catalog.lookup_magic(P, db, opener)
assert r["found"] and r["set"] == "Magic 2010" and r["confidence"] == 1.0 and not r["simulated"]
assert r["image_url"] and "URL reference only" in r["image_rights"] and r["source"] == "Scryfall API"
n = len(calls)
r2 = catalog.lookup_magic(P, db, opener)
assert r2["cached"] and len(calls) == n, "verified cache must not refetch"

r3 = catalog.lookup_magic({**P, "finish": "foil"}, db, opener)  # printing separate by finish
assert r3["found"] and r3["finish"] == "foil" and not r3["cached"]

r4 = catalog.lookup_magic({**P, "finish": "etched"}, db, opener)  # no substitute finish
assert not r4["found"] and r4.get("conflict")

r5 = catalog.lookup_magic({**P, "name": "Counterspell"}, db, opener)  # name conflict flagged
assert not r5["found"] and r5.get("conflict")

r6 = catalog.lookup_magic({"name": "Nope", "set_code": "XXX", "number": "999"}, db, opener)
assert not r6["found"] and "Nothing invented" in r6["note"]

r7 = catalog.lookup_magic({"name": "Lightning Bolt", "number": "146"}, db, opener)
assert not r7["found"] and "Nothing guessed" in r7["note"]

# Conflict on refresh: cached kept, conflict row flagged
bad = dict(FIX, rarity="mythic")
def opener2(req, timeout=15): return Resp(bad)
r8 = catalog.lookup_magic(P, db, opener2, force_refresh=True)
assert r8["found"] and r8["rarity"] == "common" and r8.get("conflicts_flagged") == ["rarity"], r8

print("test_phase3: ALL PASS")
