"""Exact Bayes PCS for a single known-rate leader with independent blocks.
All arms share block size, block count, p, q and rho. Not empirical CyberGym data.
"""
from fractions import Fraction as F
from math import comb, prod
from collections import defaultdict
from clustered_selection import weights, pcs


def histograms(m, d):
    if d == 1:
        yield (m,)
    else:
        for c in range(m + 1):
            for tail in histograms(m-c, d-1):
                yield (c,) + tail


def multinomial(h):
    n, a = sum(h), 1
    for c in h:
        a *= comb(n,c); n -= c
    return a


def score_distribution(m,b,p,q,rho):
    if type(m) is not int or m<0 or not 0<F(p)<F(q)<1:
        raise ValueError('require nonnegative block count and interior p<q')
    a, da = weights(b,p,rho); z,dz = weights(b,q,rho)
    out = defaultdict(lambda: [0,0])
    for h in histograms(m,b+1):
        u=prod(x**j for x,j in zip(a,h)); v=prod(x**j for x,j in zip(z,h))
        s=F(v,u) # common denominator factor (da/dz)^m cancels
        c=multinomial(h); out[s][0]+=c*u; out[s][1]+=c*v
    assert sum(u for u,v in out.values())==da**m
    assert sum(v for u,v in out.values())==dz**m
    return sorted(out.items()), da**m,dz**m


def bayes_pcs(m,b,p,q,k,rho):
    if type(k) is not int or k<2: raise ValueError('require k>=2')
    rows,da,dz=score_distribution(m,b,p,q,rho)
    below,total=0,0
    for _,(u,v) in rows:
        c=below+u
        s=(c**k-below**k)//u
        total+=v*s; below=c
    return F(total,k*dz*da**(k-1))
