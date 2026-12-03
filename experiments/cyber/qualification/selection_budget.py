"""Stable O(n) max-count PCS and Fano bounds, independent homogeneous model.
Not evidence of CyberGym level-2 performance or general adaptive allocation.
"""
import math


def pmf(n, p):
    if type(n) is not int or n < 0 or not 0 <= p <= 1:
        raise ValueError('invalid binomial')
    if p == 0: return [1.] + [0.] * n
    if p == 1: return [0.] * n + [1.]
    m = min(n, int((n + 1) * p))
    a = [0.] * (n + 1)
    a[m] = 1.
    for j in range(m, n):
        a[j+1] = a[j] * (n-j)/(j+1)*p/(1-p)
    for j in range(m, 0, -1):
        a[j-1] = a[j]*j/(n-j+1)*(1-p)/p
    total = math.fsum(a)
    return [x/total for x in a]


def pcs(n, p, q, k):
    if type(k) is not int or k < 2 or not 0 <= p <= q <= 1:
        raise ValueError('invalid screen')
    f, l = pmf(n,p), pmf(n,q)
    below = 0.
    terms = []
    for mass, lead in zip(f,l):
        c = min(1., below + mass)
        if c == 0: win = 0.
        elif mass == 0: win = c**(k-1)
        else:
            x = min(1., mass/c)
            win = c**(k-1) * (1. if x == 1 else -math.expm1(k*math.log1p(-x))) / (k*x)
        terms.append(lead*win)
        below = c
    return min(1., max(0., math.fsum(terms)))


def kl(p,q):
    if p == q: return 0.
    if q in (0,1): return math.inf
    return (p*math.log(p/q) if p else 0.) + ((1-p)*math.log((1-p)/(1-q)) if p<1 else 0.)


def lower_bounds(p,q,k,error):
    if not 0 <= p <= q <= 1 or type(k) is not int or k<2 or not 0<error<.5:
        raise ValueError('invalid parameters')
    if p==q: return math.inf, math.inf
    swap=kl(p,q)+kl(q,p)
    r=p+(q-p)/k
    info=kl(q,r)+(k-1)*kl(p,r)
    entropy=-error*math.log(error)-(1-error)*math.log1p(-error)
    numerator=math.log(k)-entropy-error*math.log(k-1)
    return max(1,math.ceil(kl(1-error,error)/swap)), max(1,math.ceil(numerator/info))


def minimum_budget(p,q,k,error,cap=1000000):
    """Numerical threshold, not interval-certified; None if cap insufficient."""
    if type(cap) is not int or cap<1 or not 0<error<.5:
        raise ValueError('invalid budget')
    if pcs(0,p,q,k)>=1-error: return 0
    if p==q: return None
    lo,hi=0,1
    while hi<cap and pcs(hi,p,q,k)<1-error:
        lo,hi=hi,min(2*hi,cap)
    if pcs(hi,p,q,k)<1-error: return None
    while hi-lo>1:
        mid=(hi+lo)//2
        if pcs(mid,p,q,k)>=1-error: hi=mid
        else: lo=mid
    return hi
