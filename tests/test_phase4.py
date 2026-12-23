"""V0.4.0 Phase 4 pricing tests: TCGCSV fixture (recorded live M10 data),
exact printing/finish, condition rule, 7-day reuse, stale flag, manual
review paths, eBay manual flag. No network."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pricing

FIX = json.load(open(os.path.join(os.path.dirname(__file__),
                                  "fixtures", "tcgcsv_m10.json")))
calls = []

class Resp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass

def opener(req, timeout=20):
    url = req.full_url
    calls.append(url)
    assert "CardFlowSyncOS" in req.headers.get("User-agent", ""), req.headers
    if url.endswith("last-updated.txt"):
        return Resp(b"2026-12-21T20:06:23+0000")
    for kind in ("groups", "products", "prices"):
        if url.endswith("/" + kind):
            return Resp(json.dumps(FIX[kind]).encode())
    raise AssertionError(url)

def fresh():
    return os.path.join(tempfile.mkdtemp(), "t.db")

BOLT = {"game": "Magic", "name": "Lightning Bolt", "set_code": "M10",
        "number": "146", "finish": "nonfoil", "condition": "Near Mint"}

# 1. Exact price from fixture; source/date/condition basis saved; eBay manual
db = fresh(); calls.clear()
r = pricing.lookup_price(BOLT, db, opener=opener)
assert r["found"] and r["market_price"] == 1.67 and r["sub_type"] == "Normal", r
assert r["source"] == "TCGCSV (authorized feed)" and r["feed_updated"], r
assert "not condition-specific" in r["condition_basis"], r
assert r["ebay"]["manual_review"] and "never scraped" in r["ebay"]["note"], r
assert not r["cached"] and not r["stale"], r
n_calls = len(calls)

# 2. 7-day reuse: second lookup makes zero requests
r2 = pricing.lookup_price(BOLT, db, opener=opener)
assert r2["found"] and r2["cached"] and r2["market_price"] == 1.67, r2
assert len(calls) == n_calls, calls

# 3. Foil is a separate exact finish price
rf = pricing.lookup_price({**BOLT, "finish": "foil"}, db, opener=opener)
assert rf["found"] and rf["sub_type"] == "Foil" and rf["market_price"] == 12.5, rf

# 4. Non-Near-Mint condition: manual review, NM price never substituted
for cond in ("Lightly Played", "Heavily Played", "Damaged"):
    rc = pricing.lookup_price({**BOLT, "condition": cond}, db, opener=opener)
    assert not rc["found"] and rc["manual_review"], rc
    assert "never" in rc["note"] and "substituted" in rc["note"], rc

# 5. Unavailable finish / wrong number / unknown set: manual, no substitute
for bad in ({**BOLT, "finish": "etched"}, {**BOLT, "number": "999"},
            {**BOLT, "set_code": "ZZZ"}, {**BOLT, "name": "Counterspell"}):
    rb = pricing.lookup_price(bad, fresh(), opener=opener)
    assert not rb["found"] and rb["manual_review"], rb

# 6. Missing set: nothing guessed
rm = pricing.lookup_price({"game": "Magic", "name": "Lightning Bolt",
                           "number": "146"}, fresh(), opener=opener)
assert not rm["found"] and rm["manual_review"], rm

# 7. Stale: price >7 days old + refresh fails -> old price flagged stale
db2 = fresh()
pricing.lookup_price(BOLT, db2, opener=opener)
def dead(req, timeout=20):
    raise OSError("network down")
rs = pricing.lookup_price(BOLT, db2, opener=dead,
                          now=time.time() + 8 * 86400)
assert rs["found"] and rs["stale"] and rs["market_price"] == 1.67, rs
assert "stale" in rs["note"], rs

# 8. Stale but refresh works -> fresh price, not stale
rr = pricing.lookup_price(BOLT, db2, opener=opener,
                          now=time.time() + 8 * 86400)
assert rr["found"] and not rr["stale"], rr

# 9. Dashboard wiring: sync_os.lookup attaches pricing (fixture-free paths
#    that must not need network: non-NM condition manual flag)
os.environ["SYNC_OS_DB"] = fresh()
import sync_os
sync_os.DB_PATH = os.environ["SYNC_OS_DB"]
out = sync_os.lookup({**BOLT, "condition": "Heavily Played"})
assert out["pricing"]["manual_review"] and not out["pricing"]["found"], out
assert "Market $" in sync_os.PAGE and "manual review" in sync_os.PAGE
assert sync_os.VERSION == "0.5.23 Alpha"

print("ALL PASS phase4")
