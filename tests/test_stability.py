"""V0.5.17 stability: multi-cycle simulated run, no stalls, >1000/min.
Simulates server queue with immediate refill (unique cycle, deep prefill)
feeding client _lookup_jobs in continuous chunks."""
import os, sys, time
os.environ["SYNC_OS_DB"] = "/tmp/test_stability.db"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sync_os

# stub lookup: 5ms/card cached-feed-like
sync_os.lookup = lambda c, allow_simulated=True: (time.sleep(0.005), {"found": True, "market": 1.0})[1]
sync_os.submit = lambda payload, pri=2, remote_id=None, status="pending": {"id": remote_id or "x"}

def make_jobs(n_sets, cards_per=200):
    return [{"id": f"job-{i}", "priority": 3, "payload": {"kind": "set", "game": "Magic",
             "set_name": f"Set{i}", "cards": [{"name": f"C{j}", "game": "Magic"} for j in range(cards_per)]}}
            for i in range(n_sets)]

# server queue: prefill 10000 cards, refill immediate when below, unique cycle each time
queue = make_jobs(50)  # 10000 cards
cycles_seen = set(); total_cards = 0; stalls = 0
t0 = time.time(); rounds = 0
while rounds < 6:
    rounds += 1
    # claim up to CLAIM_CARDS
    claim, cards = [], 0
    while queue and cards < sync_os.CLAIM_CARDS:
        j = queue.pop(0); claim.append(j); cards += len(j["payload"]["cards"])
    if not claim:
        stalls += 1
        cycle = f"c{time.time()}-{rounds}"  # unique: never dedupe-blocked
        assert cycle not in cycles_seen; cycles_seen.add(cycle)
        queue.extend(make_jobs(50)); continue
    done = sync_os._lookup_jobs(claim)
    handled = sum(len(r["result"].get("cards") or []) or 1 for _, r in done)
    total_cards += handled
    assert sync_os.cycle_wait(handled) == 0, "work done must poll next chunk immediately"
    # immediate refill keeps queue deep
    if sum(len(j["payload"]["cards"]) for j in queue) < 10000:
        queue.extend(make_jobs(25))
elapsed = time.time() - t0
rate = total_cards / elapsed * 60
print(f"rounds={rounds} cards={total_cards} elapsed={elapsed:.2f}s rate={rate:.0f}/min stalls={stalls}")
assert stalls == 0 and total_cards >= 10000 and rate > 1000
assert sync_os.cycle_wait(0) == 0.5
assert sync_os.CLAIM_CARDS == 2000 and sync_os.WORKERS == 24
# stats merge never blanks
old = {"games": [{"game": "Lorcana", "cards": 5000, "photos": 4900, "prices": 4800}],
       "overall": {"cards": 5000}}
new = {"games": [{"game": "Lorcana", "cards": None, "photos": None, "prices": None}], "overall": {}}
merged = sync_os._merge_catalog(old, new)
assert merged["games"][0]["cards"] == 5000, merged
print("ALL PASS test_stability")
