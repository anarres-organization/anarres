"""Exact two-arm selection under IID matched tasks, known rational joint law.
Not a fitted model or a multi-arm/shared-task independence assumption.
"""
from fractions import Fraction as F
from math import comb, lcm

def distribution(p,q,joint):
    p,q,joint=map(F,(p,q,joint))
    if not 0<=p<=q<=1 or not max(F(0),p+q-1)<=joint<=p:
        raise ValueError('invalid marginals or joint probability')
    # Difference X_leader-X_other: -1,0,+1.
    return p-joint,1-p-q+2*joint,q-joint

def pcs(n,p,q,joint):
    if type(n) is not int or n<0: raise ValueError('invalid n')
    neg,zero,pos=distribution(p,q,joint)
    d=lcm(neg.denominator,zero.denominator,pos.denominator)
    a,b,c=(int(x*d) for x in (neg,zero,pos))
    v=[1]
    for _ in range(n):
        w=[0]*(len(v)+2)
        for i,x in enumerate(v):
            w[i]+=a*x;w[i+1]+=b*x;w[i+2]+=c*x
        v=w
    assert sum(v)==d**n
    return F(2*sum(v[n+1:])+v[n],2*d**n)

def conditional(n,p,q,joint):
    """Independent exact check by conditioning on number of discordant pairs."""
    if type(n) is not int or n<0: raise ValueError('invalid n')
    a,b,c=distribution(p,q,joint); t=a+c
    if not t:return F(1,2)
    r=c/t
    # conditional majority with half-credit ties
    result=F(0)
    for m in range(n+1):
        s=sum((F(comb(m,j))*r**j*(1-r)**(m-j) for j in range(m//2+1,m+1)),F(0))
        if m%2==0:s+=F(comb(m,m//2),2)*r**(m//2)*(1-r)**(m//2)
        result+=comb(n,m)*t**m*b**(n-m)*s
    return result

def minimum_budget(p,q,joint,target=F(19,20),limit=10000):
    """First attained budget (exact). O(n^2) integer operations, O(n) states."""
    target=F(target)
    if not F(1,2)<target<1 or not F(p)<F(q):raise ValueError('need separated rates and nontrivial target')
    a,b,c=distribution(p,q,joint)
    d=lcm(a.denominator,b.denominator,c.denominator)
    a,b,c=(int(x*d) for x in (a,b,c));v=[1];den=1
    previous=F(1,2)
    for n in range(1,limit+1):
        w=[0]*(len(v)+2)
        for i,x in enumerate(v):
            w[i]+=a*x;w[i+1]+=b*x;w[i+2]+=c*x
        v=w;den*=d
        at=F(2*sum(v[n+1:])+v[n],2*den)
        assert previous<=at
        if at>=target:return n,previous,at
        previous=at
    raise ValueError('target not reached within limit')
