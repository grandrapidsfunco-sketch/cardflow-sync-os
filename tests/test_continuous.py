"""V0.5.9: continuous chunks 100+100+37 then idle; bulk timeout no fallback."""
import os,sys,tempfile,urllib.error
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
os.environ["SYNC_OS_DB"]=tempfile.mktemp(suffix=".db")
import sync_os
sizes=[100,100,37,0];calls=[];timeouts=[]
def fake(server,path,token,method="GET",data=None,timeout=30,**k):
    calls.append(path);timeouts.append((path,timeout))
    if path.endswith("/poll"):
        n=sizes.pop(0)
        return {"jobs":[{"id":f"j{len(calls)}-{i}","priority":3,"payload":{"game":"Magic","name":f"C{i}"}} for i in range(n)]}
    return {"ok":True}
sync_os._request=fake
sync_os.lookup=lambda payload,allow_simulated=True:{"found":True,"name":payload["name"]}
sync_os.load_config=lambda:{"server_url":"https://cardflow-beta-production.up.railway.app","device_token":"t","mode":"live","device_name":"Dustin-PC"}
sync_os.client_loop(max_cycles=4)
polls=[c for c in calls if c.endswith("/poll")];results=[c for c in calls if c.endswith("/result")]
assert len(polls)==4 and len(results)==3,(polls,results)
assert all(t==45 for p,t in timeouts if p.endswith("/result")),timeouts
assert sync_os.cycle_wait(100)==0 and sync_os.cycle_wait(37)==0 and sync_os.cycle_wait(0)==2
print("4 cycles: 100+100+37 done, 3 bulk results, then idle poll - ALL PASS")
