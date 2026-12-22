import os, sys, tempfile, time, json
os.environ["SYNC_OS_DB"]=os.path.join(tempfile.mkdtemp(),"test.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__),".."))
import sync_os as s

def run_all():
    while s.process_one(): pass

# dedupe
a=s.submit({"game":"Pokemon","name":"Pikachu","number":"049/198"},1)
b=s.submit({"game":"Pokemon","name":"Pikachu","number":"049/198"},1)
assert b["duplicate"] and a["id"]==b["id"], "dedupe"
# priority + process
s.submit({"game":"Magic","name":"Lightning Bolt","number":"146"},3)
run_all(); st=s.stats(); assert st["counts"].get("done")==2, st
# unknown not invented
s.submit({"game":"Pokemon","name":"Nope","number":"999"},2); run_all()
job=[j for j in s.stats()["jobs"] if "Nope" in j["payload"]][0]
assert json.loads(job["result"])["found"] is False
# retry/backoff then success
s.submit({"game":"Pokemon","name":"Pikachu","number":"049/198","simulate_fail":True,"fail_times":1},1)
s.process_one()
j=[x for x in s.stats()["jobs"] if "simulate_fail" in x["payload"]][0]
assert j["status"]=="pending" and j["attempts"]==1, j
c=s.db(); c.execute("UPDATE jobs SET next_try=0"); c.commit(); c.close(); run_all()
j=[x for x in s.stats()["jobs"] if "simulate_fail" in x["payload"]][0]
assert j["status"]=="done", j
# pause blocks
s.set_state("paused"); s.submit({"game":"Magic","name":"Lightning Bolt","number":"146","x":1},1)
assert s.process_one() is False
s.set_state("running"); run_all()
# crash recovery
c=s.db(); c.execute("UPDATE jobs SET status='running' WHERE status='done'"); c.commit(); c.close()
assert s.recover()>=1
print("ALL PHASE 1 TESTS PASS")
