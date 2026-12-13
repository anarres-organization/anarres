from bayes_selection import *
from itertools import product
import json,time,platform
from pathlib import Path

def brute(m,b,p,q,k,rho):
    a,da=weights(b,p,rho);z,dz=weights(b,q,rho)
    states=[]
    for seq in product(range(b+1),repeat=m):
        u=prod(a[i] for i in seq);v=prod(z[i] for i in seq)
        states.append((F(v,u),F(u,da**m),F(v,dz**m)))
    result=F(0)
    for c in product(states,repeat=k):
        scores=[s[0] for s in c]
        if scores[0]==max(scores):result+=c[0][2]*prod(s[1] for s in c[1:])/scores.count(scores[0])
    return result

t0=time.perf_counter(); checks=0
for m,b,k,rho,p,q in product([0,1,2],[1,2,3],[2,3],[F(0),F(1,3)],[F(1,5)],[F(2,5),F(4,5)]):
    v=bayes_pcs(m,b,p,q,k,rho);assert v==brute(m,b,p,q,k,rho);checks+=1
    assert v>=pcs(m*b,b,p,q,k,rho);checks+=1
    if rho==0 or b==1 or m<=1:assert v==pcs(m*b,b,p,q,k,rho);checks+=1
rows=[]
for m,b,rho,k in product([5,10,20],[2,3],[F(1,10),F(3,10),F(3,5)],[3,10]):
    p,q=F(7,200),F(161,2000)
    a=pcs(m*b,b,p,q,k,rho);v=bayes_pcs(m,b,p,q,k,rho);assert v>=a;checks+=1
    rows.append(dict(m=m,b=b,rho=float(rho),k=k,count=float(a),bayes=float(v),gain_pp=float((v-a)*100)))
result=dict(checks=checks,seconds=time.perf_counter()-t0,python=platform.python_version(),rows=rows)
Path(__file__).with_name('results.json').write_text(json.dumps(result,indent=2)+'\n');print('checks',checks,'rows',len(rows),'seconds',result['seconds']);print('max',max(rows,key=lambda r:r['gain_pp']));print('selected',*[r for r in rows if r['m']==20 and r['b']==3 and r['k']==10],sep='\n')
