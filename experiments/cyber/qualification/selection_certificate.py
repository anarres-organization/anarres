"""Certified PCS for one better Bernoulli arm, equal fixed n, uniform ties.
Rational inputs and directed Decimal rounding; no empirical Level-2 claim.
"""
from decimal import Decimal as D, localcontext, ROUND_FLOOR, ROUND_CEILING
from decimal import Underflow, Overflow, InvalidOperation, Subnormal, Clamped
from fractions import Fraction as F


def power(x, n):
    y = D(1)
    while n:
        if n & 1:
            y *= x
        n >>= 1
        if n:
            x *= x
    return y


def geometric(b, c, k):
    # Tuple for a block of m terms: (b**m, c**m, sum_{j=0}^{m-1} c**(m-1-j)*b**j).
    # Concatenation: S_(a+d) = c**d*S_a + b**a*S_d.
    # No subtraction; O(log k) positive arithmetic operations.
    rb, rc, rs = D(1), D(1), D(0)
    ab, ac, s = b, c, D(1)
    while k:
        if k & 1:
            rb, rc, rs = rb*ab, rc*ac, ac*rs + rb*s
        k >>= 1
        if k:
            ab, ac, s = ab*ab, ac*ac, (ac+ab)*s
    return rs


def dec(x):
    return D(x.numerator)/D(x.denominator)


def pmf(n, p):
    if p == 0:
        return [D(1)] + [D(0)]*n
    if p == 1:
        return [D(0)]*n + [D(1)]
    a = [power(dec(1-p), n)]
    r = dec(p/(1-p))
    for j in range(n):
        a.append(a[-1]*D(n-j)*r/D(j+1))
    return a


def endpoint(n, p, q, k, precision, rounding):
    with localcontext() as ctx:
        ctx.prec, ctx.rounding = precision, rounding
        ctx.Emin, ctx.Emax = -999999999, 999999999
        for sig in (Underflow, Overflow, InvalidOperation, Subnormal, Clamped):
            ctx.traps[sig] = True
        below, total = D(0), D(0)
        for f, l in zip(pmf(n,p), pmf(n,q)):
            c = below+f
            total += l*geometric(below,c,k)/D(k)
            below = c
        return total


def interval(n, p, q, k, precision=40):
    # Decimal strings or Fraction preserve intended rational rates; floats do not.
    if isinstance(p,float) or isinstance(q,float):
        raise TypeError('pass rational rates, not binary floats')
    p,q = F(p),F(q)
    if type(n) is not int or n<0 or type(k) is not int or k<2 or not 0<=p<=q<=1 or type(precision) is not int or precision<10:
        raise ValueError('invalid model parameters')
    lo = max(D(0),endpoint(n,p,q,k,precision,ROUND_FLOOR))
    hi = min(D(1),endpoint(n,p,q,k,precision,ROUND_CEILING))
    if lo>hi:
        raise ArithmeticError('invalid enclosure')
    return lo,hi


def certify_threshold(n,p,q,k,error=F(1,20),precision=40):
    error=F(error)
    if type(n) is not int or n<1 or not 0<error<F(1,2):
        raise ValueError('invalid threshold parameters')
    prev=interval(n-1,p,q,k,precision)
    at=interval(n,p,q,k,precision)
    # Max-count with uniform ties is symmetric Bayes optimal for known p<q.
    # Ignoring extra observations proves monotonic optimal PCS; p=q is constant.
    if not F(prev[1]) < 1-error <= F(at[0]):
        raise ArithmeticError('threshold not certified at this precision/budget')
    return prev,at
