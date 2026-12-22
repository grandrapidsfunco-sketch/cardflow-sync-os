import sys,os,json,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..'))
import pricing, sync_os
from research.orchestrator import verify
from research.base import ResearchRequest, Candidate
# label counts: any ambiguous does not label whole set human-only
r=sync_os._set_result({'game':'Yu-Gi-Oh','set_name':'AP08'},
  [{'found':True},{'found':True},{'found':False,'manual_review':True}])
assert (r['found_count'],r['manual_count'],r['found'])==(2,1,True),r
# live-claimed set job is running, local worker cannot overwrite
sync_os.DB_PATH=tempfile.mktemp(suffix='.db')
lid=sync_os.submit({'kind':'set','game':'Yu-Gi-Oh','cards':[{'name':'A'}]},3,remote_id='r9',status='running')
assert sync_os.process_one() is False  # nothing pending to steal
sync_os._finish_local(lid['id'],r)
c=sync_os.db();row=c.execute("SELECT result FROM jobs WHERE id=?",(lid['id'],)).fetchone();c.close()
assert json.loads(row['result'])['found_count']==2
# YuGiOh promo: exact number, generic Normal, single Unlimited edition, (UTR) suffix
def opener_factory(subtypes):
    def opener(req,timeout=20):
        url=req.full_url
        class R:
            def __enter__(s):return s
            def __exit__(s,*a):pass
            def read(s):
                if 'last-updated' in url:return b'2026-12-22'
                if url.endswith('/groups'):data=[{'groupId':1671,'name':'Astral Pack 8','abbreviation':'AP08'}]
                elif url.endswith('/products'):data=[{'productId':1,'name':'Trishula, Dragon of the Ice Barrier (UTR)','imageUrl':'https://img/x.jpg','url':'https://tcg/x','extendedData':[{'name':'Number','value':'AP08-EN001'},{'name':'Rarity','value':'Ultimate Rare'}]}]
                else:data=[{'productId':1,'subTypeName':st,'marketPrice':10.0,'lowPrice':9,'midPrice':11} for st in subtypes]
                return json.dumps({'results':data}).encode()
        return R()
    return opener
db=tempfile.mktemp(suffix='.db')
payload={'game':'Yu-Gi-Oh','name':'Trishula, Dragon of the Ice Barrier','set_name':'Astral Pack 8','number':'AP08-EN001','finish':'Normal','condition':'Near Mint'}
ident=pricing.lookup_identity(payload,db,opener=opener_factory(['Unlimited']))
assert ident['found'] and ident['finish']=='Unlimited',ident
price=pricing.lookup_price(payload,tempfile.mktemp(suffix='.db'),opener=opener_factory(['Unlimited']))
assert price['found'] and price['sub_type']=='Unlimited',price
# multiple editions: identity found, price manual (no guessed edition)
ident2=pricing.lookup_identity(payload,tempfile.mktemp(suffix='.db'),opener=opener_factory(['Unlimited','1st Edition']))
assert ident2['found'] and ident2['finish']=='' and len(ident2['editions'])==2,ident2
price2=pricing.lookup_price(payload,tempfile.mktemp(suffix='.db'),opener=opener_factory(['Unlimited','1st Edition']))
assert not price2['found'] and 'editions' in price2['note'],price2
# orchestrator verify accepts cleaned name + generic finish
req=ResearchRequest.from_payload(payload)
cand=Candidate(source='x',game='Yu-Gi-Oh',name='Trishula, Dragon of the Ice Barrier (UTR)',set_code='AP08',set_name='Astral Pack 8',number='AP08-EN001',finish='Unlimited')
assert verify(req,cand)==[],verify(req,cand)
print('ALL PASS')
