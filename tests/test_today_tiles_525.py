"""V0.5.25: Cards/Jobs processed today tiles, ET reset, lifetime kept."""
import os, sys, tempfile, json
os.environ["SYNC_OS_DB"] = tempfile.mktemp(suffix=".db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sync_os as s

assert s.VERSION.startswith("0.5.25")
assert "Cards processed today" in s.PAGE and "Jobs done today" in s.PAGE
assert "Total cards processed" in s.PAGE
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["cards_processed_today"] == 0 and ct["jobs_done_today"] == 0, ct
# mark a job done -> today + lifetime both move
c = s.db()
c.execute("INSERT INTO jobs(id,payload,status,created,updated) VALUES('j1',?,'pending',0,0)",
          (json.dumps({"kind": "set", "cards": [{}, {}, {}]}),)); c.commit()
s._mark_done(c, "j1", {"kind": "set"}); c.commit(); c.close()
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["cards_processed_today"] == 3 and ct["jobs_done_today"] == 1, ct
assert ct["cards_processed"] == 3, ct
# yesterday bucket resets today, lifetime untouched
c = s.db()
c.execute("INSERT OR REPLACE INTO state(k,v) VALUES('processed_today',?)",
          (json.dumps({"date": "2000-01-01", "cards": 999, "jobs": 9}),)); c.commit()
ct = s.job_counters(c); c.close()
assert ct["cards_processed_today"] == 0 and ct["jobs_done_today"] == 0, ct
assert ct["cards_processed"] == 3, ct
# server restore today (same ET date, higher) wins; stale date ignored
s.restore_totals({"today_date": s._et_today(), "cards_processed_today": 50, "jobs_done_today": 7})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["cards_processed_today"] == 50 and ct["jobs_done_today"] == 7, ct
s.restore_totals({"today_date": "2000-01-01", "cards_processed_today": 9999, "jobs_done_today": 999})
c = s.db(); ct = s.job_counters(c); c.close()
assert ct["cards_processed_today"] == 50, ct
print("today tiles 525 PASS")
