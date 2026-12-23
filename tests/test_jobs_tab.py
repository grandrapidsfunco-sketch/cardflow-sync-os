import os,sys,tempfile
os.environ["SYNC_OS_DB"]=os.path.join(tempfile.mkdtemp(),"t.db")
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync_os as s
# set job 3 cards + single pending
a=s.submit({"kind":"set","game":"Magic","set_name":"M10","cards":[{"name":"A"},{"name":"B"},{"name":"C"}]},2,remote_id="r1")
b=s.submit({"game":"Pokemon","name":"Pikachu","number":"1"},2,remote_id="r2")
c=s.db(); ct=s.job_counters(c); c.close()
assert ct=={"jobs_waiting":2,"jobs_done":0,"jobs_failed":0,"cards_waiting":4,"cards_processed":0},ct
s._finish_local(a["id"],{"kind":"set","found_count":3,"manual_count":0})
s._finish_local(a["id"],{"kind":"set"})  # duplicate finish must not double count
c=s.db(); ct=s.job_counters(c); c.close()
assert ct["jobs_done"]==1 and ct["cards_processed"]==3 and ct["cards_waiting"]==1,ct
# persisted across "restart": counter in state table, stats exposes it
st=s.stats(); assert st["counters"]["cards_processed"]==3
assert "Total cards processed" in s.PAGE and "Cards waiting" in s.PAGE and "<h3>Jobs</h3>" in s.PAGE
assert s.VERSION=="0.5.19 Alpha"
print("test_jobs_tab ALL PASS",ct)
