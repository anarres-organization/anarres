"""Exact fixed-budget PCS with independent beta-binomial blocks within each arm.
Exploratory sensitivity model, NOT a fit to CyberGym or real training data.
Each arm has independent blocks; arms are independent. Within a block,
X | theta ~ Binomial(b,theta), theta ~ Beta(p*t,(1-p)*t), t=(1-rho)/rho.
All blocks have same b; the rule is still max total count, uniform ties.
No optimality claim for clustered data. Rational inputs; integer convolution.
"""
from fractions import Fraction as F
from math import comb, lcm, prod

def rising(a,n):
    return prod((a+j for j in range(n)),start=F(1))

def weights(b,p,rho):
    p,rho=F(p),F(rho)
    if type(b) is not int or b<1 or not 0<=p<=1 or not 0<=rho<1:
        raise ValueError('invalid block parameters')
    if p==0:return [1]+[0]*b,1
    if p==1:return [0]*b+[1],1
    if rho==0:
        return [comb(b,x)*p.numerator**x*(p.denominator-p.numerator)**(b-x) for x in range(b+1)],p.denominator**b
    t=(1-rho)/rho
    vals=[F(comb(b,x))*rising(p*t,x)*rising((1-p)*t,b-x)/rising(t,b) for x in range(b+1)]
    d=lcm(*(v.denominator for v in vals));w=[int(v*d) for v in vals]
    assert sum(w)==d
    return w,d

def conv(a,b):
    out=[0]*(len(a)+len(b)-1)
    for i,x in enumerate(a):
        if x:
            for j,y in enumerate(b):
                if y:out[i+j]+=x*y
    return out

def distribution(n,b,p,rho):
    if type(n) is not int or type(b) is not int or n<0 or b<1 or n%b:
        raise ValueError('budget must be a nonnegative multiple of block size')
    if n==0:return [1],1
    if F(rho)==0 or b==1:return weights(n,p,F(0))
    a,d=weights(b,p,rho);out=[1]
    for _ in range(n//b):out=conv(out,a)
    D=d**(n//b);assert sum(out)==D
    return out,D

def pcs(n,b,p,q,k,rho):
    if type(k) is not int or k<2 or not 0<=F(p)<=F(q)<=1:raise ValueError('invalid model')
    f,df=distribution(n,b,p,rho);l,dl=distribution(n,b,q,rho)
    below,total=0,0
    for mass,lead in zip(f,l):
        c=below+mass
        # Integer quotient is exact: (C^K-B^K)/(C-B).
        s=(c**k-below**k)//mass if mass else k*below**(k-1)
        total+=lead*s;below=c
    return F(total,k*dl*df**(k-1))
