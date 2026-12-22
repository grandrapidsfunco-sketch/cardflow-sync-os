"""V0.5.17: hung lookup cannot freeze chunk; set job not stolen; feed single-flight."""
import os,sys,tempfile,time,threading
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
os.environ["SYNC_OS_DB"]=tempfile.mktemp(suffix=".db")
import sync_os, pricing
assert sync_os.VERSION=="0.5.17 Alpha"
sync_os.CHUNK_TIMEOUT=2
def fake_lookup(payload,allow_simulated=True):
    if payload.get("name")=="Hang": time.sleep(30)
    return {"found":True,"name":payload.get("name")}
sync_os.lookup=fake_lookup
jobs=[{"id":"j1","priority":3,"payload":{"kind":"set","game":"Magic","set_name":"S",
  "cards":[{"game":"Magic","name":n} for n in ("A","Hang","B")]}}]
t=time.time(); done=sync_os._lookup_jobs(jobs); dt=time.time()-t
cards=done[0][1]["result"]["cards"]
assert dt<10,dt
assert cards[0]["found"] and cards[2]["found"],cards
assert cards[1]["manual_review"] and "timed out" in cards[1]["note"],cards[1]
print(f"hung card flagged, chunk finished in {dt:.1f}s")
# recovered set job: worker fails it fast, never lookup-as-single
sync_os.lookup=lambda p,allow_simulated=True:(_ for _ in ()).throw(AssertionError("stolen"))
sync_os.submit({"kind":"set","cards":[{"name":"X"}]},3,remote_id="r-set",status="pending")
assert sync_os.process_one() is True
c=sync_os.db(); st=c.execute("SELECT status FROM jobs WHERE remote_id='r-set'").fetchone()[0]; c.close()
assert st=="failed",st
# feed single-flight: concurrent same-key fetch happens once
db=tempfile.mktemp(suffix=".db"); c=pricing._db(db)
calls=[]
def opener(req,timeout=20):
    calls.append(req.full_url); time.sleep(0.2)
    class R:
        def __enter__(s): return s
        def __exit__(s,*a): pass
        def read(s): return b"2026-12-22" if "last-updated" in req.full_url else b'{"results":[1]}'
    return R()
def go():
    cc=pricing._db(db); pricing._feed_json(cc,"k","http://x/y",opener); cc.close()
ts=[threading.Thread(target=go) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
assert len(calls)==2,calls  # last-updated + data, once total
print("watchdog + no-steal + single-flight ALL PASS")
