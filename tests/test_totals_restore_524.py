"""V0.5.24: fresh local folder restores Jobs done / cards processed
from CardFlow server totals; never downgrades a higher local total;
partial six-game counts never claim complete in the catalog merge."""
import os, sys, tempfile
os.environ["SYNC_OS_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync_os as s

assert s.VERSION == "0.5.24 Alpha"
# Fresh folder: zero tiles before restore.
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["jobs_done"] == 0 and ct["cards_processed"] == 0, ct
# Server says 14,999 jobs / 240,000 cards: tiles restore.
s.restore_totals({"jobs_done": 14999, "cards_processed": 240000})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["jobs_done"] == 14999 and ct["cards_processed"] == 240000, ct
# New local work adds on top, no double count of the baseline.
a = s.submit({"kind": "set", "game": "Lorcana", "set_name": "TFC",
              "cards": [{"name": "A"}, {"name": "B"}]}, 2, remote_id="r1")
s._finish_local(a["id"], {"kind": "set", "found_count": 2, "manual_count": 0})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["jobs_done"] == 15000 and ct["cards_processed"] == 240002, ct
# Server now reports the same totals including that job: no jump.
s.restore_totals({"jobs_done": 15000, "cards_processed": 240002})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["jobs_done"] == 15000 and ct["cards_processed"] == 240002, ct
# A smaller/partial server answer never downgrades local totals.
s.restore_totals({"jobs_done": 10, "cards_processed": 10})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["jobs_done"] == 15000 and ct["cards_processed"] == 240002, ct
# Catalog merge: a counting (partial) game keeps overall incomplete,
# and restore totals survive a merge with a blank refresh.
old = {"games": [{"game": "Lorcana", "cards": 100, "photos": 90, "prices": 80,
                  "counting": True}],
       "overall": {"cards": None}, "jobs_done": 15000, "cards_processed": 240002}
new = {"games": [{"game": "Lorcana", "cards": 120, "photos": 100, "prices": 90,
                  "counting": True}],
       "overall": {"cards": None}, "jobs_done": None, "cards_processed": None}
m = s._merge_catalog(old, new)
assert m["games"][0]["cards"] == 120, m
assert not (m.get("overall") or {}).get("complete"), m
assert m["jobs_done"] == 15000 and m["cards_processed"] == 240002, m
assert "(counting" in s.PAGE
print("test_totals_restore_524 PASS", ct)
