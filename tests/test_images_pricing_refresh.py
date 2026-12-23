#!/usr/bin/env python3
"""Image-reference + pricing-refresh tests (Dustin 2026-12-22). No network."""
import json, os, sqlite3, sys, tempfile, time, urllib.error
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pricing
from research import ResearchEngine, SourceModule, Candidate
from research.images import check_image_link

REQ = {"game": "Magic", "name": "Lightning Bolt", "set_code": "M10",
       "number": "146", "finish": "nonfoil", "language": "en",
       "artwork_id": "art-1"}
IMG = "https://img.example/bolt.jpg"
PAGE = "https://shop.example/product/123"

def cand(source="A", **kw):
    d = dict(source=source, game="Magic", name="Lightning Bolt", set_code="M10",
             set_name="Magic 2010", number="146", finish="nonfoil",
             image_url=IMG, image_rights="reference only", language="en",
             artwork_id="art-1", source_url=PAGE, permissions="test",
             confidence=0.9, collected_at=time.time())
    d.update(kw); return Candidate(**d)

class Fake(SourceModule):
    status = "enabled"; games = ("magic",); permitted_use = "test"
    def __init__(self, per_call):
        self.name = "Fake"; self.priority = 10
        self.per_call = per_call; self.calls = 0
    def lookup(self, request):
        r = self.per_call[min(self.calls, len(self.per_call) - 1)]
        self.calls += 1
        return list(r)

def fresh(): return os.path.join(tempfile.mkdtemp(), "t.db")

# 1. Image attempted, verified exact, separate from product page, returned
db = fresh(); f = Fake([[cand()]])
eng = ResearchEngine([f], db); r = eng.research(REQ)
assert r["original_image_url"] == IMG and r["product_page_url"] == PAGE, r
assert r["image_verified"] and r["image_status"] == "verified", r
assert "language" in r["image_verification"] and "artwork" in r["image_verification"], r
assert r["image_rights"] == "reference only"
# reuse: cached, no repeat search
r2 = eng.research(REQ); assert r2["cached"] and f.calls == 1, r2

# 2. Wrong language/artwork/product-page-as-image rejected, flagged not used
for bad in (cand(language="ja"), cand(artwork_id="art-2"),
            cand(image_url=PAGE)):
    r = ResearchEngine([Fake([[bad]])], fresh()).research(REQ)
    assert r["found"] and not r["image_verified"], r
    assert r["original_image_url"] == "" and r["image_status"] == "rejected", r

# 3. Missing image flagged; second exact source's image fills the record
a = Fake([[cand(image_url="")]]); a.name = "NoImg"; a.priority = 10
b = Fake([[cand(source="B", confidence=0.5)]]); b.name = "Img"; b.priority = 20
r = ResearchEngine([a, b], fresh()).research(REQ)
assert r["image_verified"] and r["image_source"] == "B", r
r = ResearchEngine([Fake([[cand(image_url="")]])], fresh()).research(REQ)
assert r["image_status"] == "missing" and not r["original_image_url"], r

# 4. Broken-link check + recovery to a new verified reference
class Resp:
    status = 200
    class headers:
        @staticmethod
        def get_content_type(): return "image/jpeg"
    def __enter__(self): return self
    def __exit__(self, *a): pass
def dead_link(req, timeout=10):
    raise urllib.error.HTTPError(req.full_url, 404, "gone", {}, None)
ok, note = check_image_link(IMG, opener=lambda req, timeout=10: Resp())
assert ok, note
ok, note = check_image_link(IMG, opener=dead_link)
assert not ok and "404" in note, note
NEW = "https://img.example/bolt-v2.jpg"
db = fresh(); f = Fake([[cand()], [cand(image_url=NEW)]])
eng = ResearchEngine([f], db); eng.research(REQ)
r = eng.check_and_recover_image(REQ, opener=dead_link)
assert r["original_image_url"] == NEW and "recovered" in r["image_check"], r
# broken with no replacement: marked broken + manual review, not kept verified
db = fresh(); f = Fake([[cand()]])
eng = ResearchEngine([f], db); eng.research(REQ)
r = eng.check_and_recover_image(REQ, opener=dead_link)
assert r["image_status"] == "broken" and r["manual_review"], r
assert not r["original_image_url"], r

# --- Pricing refresh ---
FIX = json.load(open(os.path.join(os.path.dirname(__file__),
                                  "fixtures", "tcgcsv_m10.json")))
calls = []
class PResp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass
def opener(req, timeout=20):
    url = req.full_url; calls.append(url)
    if url.endswith("last-updated.txt"): return PResp(b"2026-12-21T20:06:23+0000")
    for kind in ("groups", "products", "prices"):
        if url.endswith("/" + kind): return PResp(json.dumps(FIX[kind]).encode())
    raise AssertionError(url)
BOLT = {"game": "Magic", "name": "Lightning Bolt", "set_code": "M10",
        "number": "146", "finish": "nonfoil", "condition": "Near Mint",
        "owned": True, "listed": True}
T0 = time.time()

# 5. Default 48h: reuse inside window, age shown, image ref separate
db = fresh(); calls.clear()
r = pricing.lookup_price(BOLT, db, opener=opener, now=T0)
assert r["refresh_policy"] == "48h" and r["price_age"], r
assert r["original_image_url"] != r["product_page_url"], r
assert "never" in r["listing_price_action"], r
n = len(calls)
r = pricing.lookup_price(BOLT, db, opener=opener, now=T0 + 47 * 3600)
assert r["cached"] and len(calls) == n and r["price_age_hours"] == 47.0, r

# 6. Configurable windows + manual-only never auto-refreshes
assert pricing.refresh_window("24h") == 86400
assert pricing.refresh_window("72h") == 72 * 3600
assert pricing.refresh_window("7d") == 7 * 86400
assert pricing.refresh_window("manual") is None
def dead(req, timeout=20): raise OSError("down")
r = pricing.lookup_price({**BOLT, "price_refresh": "manual"}, db,
                         opener=dead, now=T0 + 30 * 86400)
assert r["found"] and r["cached"] and r["stale"], r  # manual 30d: retained, flagged stale, date preserved
assert r["price_collected_at"] == T0 and r["price_collected_date"], r
assert "30" in r["price_age"], r

# 7. Unavailable refresh retains last price + age, stale flagged
r = pricing.lookup_price(BOLT, db, opener=dead, now=T0 + 49 * 3600)
assert r["found"] and r["stale"] and r["market_price"] == 1.67, r
assert "2" in r["price_age"] and "last known" in r["note"], r

# 8. Distributed jobs: owned/listed first, spread out, bulk-grouped, rate cap
db = fresh()
pricing.lookup_price(BOLT, db, opener=opener, now=T0)                       # listed+owned
pricing.lookup_price({**BOLT, "finish": "foil", "owned": False,
                      "listed": False}, db, opener=opener, now=T0)          # other, same set
jobs = pricing.plan_refresh_jobs(db, now=T0 + 49 * 3600, spread_hours=24)
assert len(jobs) == 2 and jobs[0]["priority"] == 0, jobs
assert jobs[0]["bulk_group"] == jobs[1]["bulk_group"], jobs  # one bulk file
assert jobs[0]["due_at"] <= jobs[1]["due_at"], jobs
due = pricing.due_refresh_jobs(db, now=T0 + 49 * 3600, max_per_minute=1)
assert len(due) == 1, due  # rate cap
# manual policy queues nothing
assert pricing.plan_refresh_jobs(db, now=T0 + 999 * 3600, policy="manual") == []

# 9. Price update never re-downloads catalog / never touches listings
assert pricing.NEVER_AUTO_REVISE_LISTING is True
tables = {r[0] for r in sqlite3.connect(db).execute(
    "SELECT name FROM sqlite_master WHERE type='table'")}
assert "catalog" not in tables, tables  # pricing db holds no catalog copy

print("test_images_pricing_refresh: ALL PASS")
