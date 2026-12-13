import itertools, unittest
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from math import comb, prod
from selection_certificate import interval, certify_threshold, geometric

def exact(n,p,q,k):
    def b(x,r): return comb(n,x)*r**x*(1-r)**(n-x)
    return sum((b(c[0],q)*prod(b(x,p) for x in c[1:])/c.count(c[0]) for c in itertools.product(range(n+1),repeat=k) if c[0]==max(c)),F(0))

class CertificateTest(unittest.TestCase):
    def test_exhaustive(self):
        for n,k,p,q in itertools.product(range(5),range(2,6),[F(0),F(1,5),F(1,2)],[F(1,2),F(4,5),F(1)]):
            with self.subTest(n=n,k=k,p=p,q=q):
                lo,hi=interval(n,p,q,k); e=exact(n,p,q,k)
                self.assertLessEqual(F(lo),e); self.assertLessEqual(e,F(hi))
    def test_geometric(self):
        with localcontext() as ctx:
            ctx.prec=500
            for b,c,k in itertools.product(map(D,['0','.1','.9']),map(D,['0','.5','1']),[1,2,3,7,16,31,100]):
                self.assertEqual(geometric(b,c,k),sum((c**(k-1-j) if k-1-j else D(1))*(b**j if j else D(1)) for j in range(k)))
    def test_equal(self):
        for k,p in itertools.product([2,10,100,10000],[F(0),F(7,200),F(1,2),F(1)]):
            lo,hi=interval(30,p,p,k); self.assertLessEqual(F(lo),F(1,k)); self.assertLessEqual(F(1,k),F(hi))
    def test_thresholds(self):
        for ratio,n in [('1.2',8763),('1.5',1563),('2.3',289),('3',142)]:
            certify_threshold(n,F(7,200),F(7,200)*F(ratio),10)
    def test_reject(self):
        with self.assertRaises(TypeError): interval(1,.1,.2,2)
        with self.assertRaises(ValueError): interval(-1,'0','1',2)
        with self.assertRaises(ArithmeticError): certify_threshold(100,'0.035','0.0805',10)

if __name__=='__main__': unittest.main()
