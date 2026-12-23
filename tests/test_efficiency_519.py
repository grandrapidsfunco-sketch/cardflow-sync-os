import os,sys,tempfile
os.environ['SYNC_OS_DB']=tempfile.mktemp(suffix='.db')
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync_os as s
assert s.VERSION=="0.5.23 Alpha"
# backoff ladder
assert 5<=s.poll_backoff(1)<=6 and 15<=s.poll_backoff(2)<=16 and 60<=s.poll_backoff(9)<=61
# content dedupe ignores server id + card order
pl={'kind':'set','game':'Lorcana','set_name':'Fabled','group_id':9,'scan':'initial-v420','cards':[{'name':'A','number':'1','game':'Lorcana'},{'name':'B','number':'2','game':'Lorcana'}]}
pl2=dict(pl,cards=list(reversed(pl['cards'])))
assert s._content_key(pl)==s._content_key(pl2)
a=s.submit(pl,3,remote_id='job-1',status='running')
s._finish_local(a['id'],{'kind':'set','found':True,'found_count':2,'manual_count':0,'cards':[{},{}]})
b=s.submit(pl2,3,remote_id='job-2',status='running')
assert b['duplicate'] and b['result']['found_count']==2
# label
assert 'Lorcana' in s._job_label(pl) and 'Fabled' in s._job_label(pl)
# pending chunks persist
s._save_pending_chunks([{'chunk_id':'x','results':[{'job_id':'j','result':{}}]}])
assert s._pending_chunks()[0]['chunk_id']=='x'
s._save_pending_chunks([])
# single-flight
assert s._POLL_LOCK.acquire(blocking=False)
try: assert s.poll_once({'server_url':'https://cardflow-beta.example','device_token':'t','mode':'live'})==0
finally: s._POLL_LOCK.release()
src=open(s.__file__).read()
assert 'cards done' in src and 'job(s) done' not in src
assert 'backing off' in src
print('efficiency-519 PASS')
