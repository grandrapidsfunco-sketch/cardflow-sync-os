"""V0.5.1: all top-ten games wired to TCGCSV primary, identical pipeline.
Fixture opener serves one exact card per category; no network."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pricing, cardflow_live

EXPECTED = {"Pokemon":3,"Magic":1,"Yu-Gi-Oh":2,"One Piece":68,"Lorcana":71,
            "Digimon":63,"Weiss Schwarz":20,"Flesh and Blood":62,
            "Star Wars Unlimited":79,"Dragon Ball":80}
assert pricing.TOP_TEN_CATEGORY_IDS == EXPECTED
for game, cid in EXPECTED.items():
    assert pricing.CATEGORIES[pricing._norm(game)] == cid, game
assert pricing.CATEGORIES["dragonballsupermasters"] == 27  # explicit only

# Finish words translate to each game's feed name, no substitution
assert pricing.finish_subtypes("Lorcana", "foil") == ["Cold Foil"]
assert pricing.finish_subtypes("Dragon Ball", "foil") == ["Holofoil"]
assert pricing.finish_subtypes("Flesh and Blood", "normal")[0] == "Normal"
assert "Unlimited Edition Normal" in pricing.finish_subtypes("Flesh and Blood", "normal")
assert pricing.finish_subtypes("Magic", "foil") == ["Foil"]

class Resp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): pass

def make_opener(cat):
    def opener(req, timeout=20):
        url = req.full_url
        if url.endswith("last-updated.txt"):
            return Resp(b"2026-12-21T20:06:23+0000")
        assert f"/tcgplayer/{cat}/" in url, url
        if url.endswith("/groups"):
            return Resp(json.dumps({"results":[{"groupId":1,"name":"Test Set","abbreviation":"TST"}]}).encode())
        if url.endswith("/products"):
            return Resp(json.dumps({"results":[{"productId":9,"name":"Test Card",
                "url":"https://example.test/p","imageUrl":"https://example.test/i.jpg",
                "extendedData":[{"name":"Number","value":"001"},{"name":"Rarity","value":"Common"}]}]}).encode())
        if url.endswith("/prices"):
            return Resp(json.dumps({"results":[{"productId":9,"subTypeName":"Normal",
                "marketPrice":1.23,"lowPrice":1.0,"midPrice":1.5}]}).encode())
        raise AssertionError(url)
    return opener

for game, cid in EXPECTED.items():
    db = os.path.join(tempfile.mkdtemp(), "t.db")
    payload = {"game":game,"name":"Test Card","set_code":"TST","number":"001",
               "finish":"normal","condition":"Near Mint"}
    ident = pricing.lookup_identity(payload, db, opener=make_opener(cid))
    assert ident["found"] and ident["category_id"] == cid, (game, ident)
    price = pricing.lookup_price(payload, db, opener=make_opener(cid))
    assert price["found"] and price["market_price"] == 1.23, (game, price)

# Dashboard rows: identical plain wording, nothing 'not wired'
rows = cardflow_live.GAMES
assert [r["game"] for r in rows] == list(EXPECTED)
assert len({r["catalog"] for r in rows}) == 1
assert len({r["pricing"] for r in rows}) == 1
assert all("not wired" not in (r["catalog"]+r["pricing"]) for r in rows)
# Feed name/number suffixes normalize identically for every game
prods=[{"name":"Charizard ex - 125/197","extendedData":[{"name":"Number","value":"125/197"}]},
       {"name":"Yokomon","extendedData":[{"name":"Number","value":"BT1-001 R"}]},
       {"name":"Monkey.D.Luffy (003)","extendedData":[{"name":"Number","value":"OP01-003"}]},
       {"name":"Monkey.D.Luffy (003) (Parallel)","extendedData":[{"name":"Number","value":"OP01-003"}]}]
assert len(pricing._exact_products(prods,"Charizard ex","125/197","pokemon"))==1
assert len(pricing._exact_products(prods,"Yokomon","BT1-001","digimon"))==1
assert len(pricing._exact_products(prods,"Monkey.D.Luffy (003)","OP01-003","one piece"))==1
assert len(pricing._exact_products(prods,"Monkey.D.Luffy","OP01-003","one piece"))==1  # Parallel stays separate
print("ALL PASS top-ten")
