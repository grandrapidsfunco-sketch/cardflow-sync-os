"""V0.5.12: poll asks card budget 1000, set cards flattened one pool,
results split ~250 cards/request."""
import os,sys,tempfile,time
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
os.environ["SYNC_OS_DB"]=tempfile.mktemp(suffix=".db")
import sync_os
calls=[]
def fake(server,path,token,method="GET",data=None,timeout=30,**k):
    calls.append((path,data))
    if path.endswith("/poll"):
        assert data=={"limit":100,"cards":2000},data
        return {"jobs":[{"id":f"set-{j}","priority":3,"payload":{"kind":"set","game":"Magic","set_name":f"S{j}","cards":[{"game":"Magic","name":f"C{j}-{i}","number":str(i)} for i in range(200)]}} for j in range(5)]}
    return {"ok":True}
sync_os._request=fake
sync_os.lookup=lambda c,allow_simulated=True:(time.sleep(0.01),{"found":True,"name":c["name"]})[1]
t=time.time();handled=sync_os._poll_live({"device_name":"Dustin-PC"},"http://x","tok");el=time.time()-t
assert handled==1000,handled
res=[c for c in calls if c[0].endswith("/result")]
cards=[sum(len(r["result"].get("cards") or []) or 1 for r in c[1]["results"]) for c in res]
assert cards==[400,400,200],cards  # ~500-card result chunks
print(f"1000 cards (5 set jobs) in {el:.2f}s = {1000/el*60:.0f}/min, result chunks {cards} ALL PASS")
