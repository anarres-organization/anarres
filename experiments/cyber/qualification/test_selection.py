import itertools, math, time, json
from fractions import Fraction as F
from selection_budget import pcs, pmf, minimum_budget, lower_bounds

def brute(n,p,q,k):
    def b(x,r): return math.comb(n,x)*r**x*(1-r)**(n-x)
    return sum((b(c[0],q)*math.prod(b(x,p) for x in c[1:])/c.count(c[0]) for c in itertools.product(range(n+1),repeat=k) if c[0]==max(c)),F(0))

def old(n,p,q,k):
    below=0.; out=[]
    for f,l in zip(pmf(n,p),pmf(n,q)):
        out.append(l*math.fsum(math.comb(k-1,j)*f**j*below**(k-1-j)/(j+1) for j in range(k)))
        below+=f
    return math.fsum(out)

checks=0
for n,k,p,q in itertools.product(range(5),range(2,6),[F(0),F(1,5),F(1,2)],[F(1,2),F(4,5),F(1)]):
    assert abs(pcs(n,float(p),float(q),k)-float(brute(n,p,q,k)))<1e-12
    checks+=1
for k,p,q in itertools.product([2,3,10,100],[0,.035,.2,.5],[.5,.8,1]):
    vals=[pcs(n,p,q,k) for n in range(51)]
    assert all(a<=b+1e-12 for a,b in zip(vals,vals[1:]))
    checks+=1
for k in [2,10,100,10000]:
    assert abs(pcs(100,.035,.035,k)-1/k)<1e-12
    checks+=1
rows=[]
for ratio in [1.2,1.5,2.3,3]:
    p=.035;q=p*ratio; k=10; e=.05
    n=minimum_budget(p,q,k,e); lo=lower_bounds(p,q,k,e)
    assert max(lo)<=n and pcs(n-1,p,q,k)<.95<=pcs(n,p,q,k)
    checks+=1; rows.append(dict(ratio=ratio,swap=lo[0],fano=lo[1],minimum=n,prev=pcs(n-1,p,q,k),at=pcs(n,p,q,k)))
t0=time.perf_counter(); a=old(1000,.035,.0805,200);t1=time.perf_counter();b=pcs(1000,.035,.0805,200);t2=time.perf_counter();assert abs(a-b)<1e-10; checks+=1
print(json.dumps(dict(checks=checks,rows=rows,benchmark=dict(n=1000,k=200,old_seconds=t1-t0,new_seconds=t2-t1,speedup=(t1-t0)/(t2-t1),difference=abs(a-b))),indent=2))
