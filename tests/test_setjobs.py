import os,sys,time
os.environ['SYNC_OS_DB']='/tmp/setjobs.db'
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sync_os
sync_os.lookup=lambda c,allow_simulated=True:{'found':c['name']!='Amb','manual_review':c['name']=='Amb','name':c['name']}
cards=[{'game':'Magic','name':f'C{i}','number':str(i),'group_id':1} for i in range(199)]+[{'game':'Magic','name':'Amb','number':'x','group_id':1}]
t=time.time();lid,r=sync_os._lookup_job({'id':'j1','priority':3,'payload':{'kind':'set','game':'Magic','set_name':'S','cards':cards}})
res=r['result'];assert res['found_count']==199 and res['manual_count']==1 and len(res['cards'])==200,res
print(f"set job 200 cards in {time.time()-t:.2f}s found=199 manual=1 ALL PASS")
