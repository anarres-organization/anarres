"""Independent fixed-budget tests for the two-arm paired model."""
from fractions import Fraction as F
from itertools import product
from math import prod
import unittest
from paired_selection import distribution, pcs, conditional, minimum_budget

class PairedSelectionTest(unittest.TestCase):
    def test_small_exact(self):
        for p,q in [(F(0),F(0)),(F(0),F(1)),(F(1,5),F(1,5)),(F(1,5),F(2,5)),(F(2,3),F(3,4)),(F(1),F(1))]:
            lo,hi=max(F(0),p+q-1),p
            for j in sorted({lo,hi,p*q,(lo+hi)/2}):
                for n in range(7):
                    with self.subTest(p=p,q=q,j=j,n=n):
                        law=distribution(p,q,j)
                        expected=sum((prod(law[i] for i in x)*(1 if sum(x)>n else F(1,2) if sum(x)==n else 0) for x in product(range(3),repeat=n)),F(0))
                        self.assertEqual(pcs(n,p,q,j),expected)
                        self.assertEqual(conditional(n,p,q,j),expected)

    def test_dependence_grid(self):
        for pi in range(1,6):
            for qi in range(pi+1,10):
                p,q=F(pi,10),F(qi,10);lo,hi=max(F(0),p+q-1),p
                for n in range(1,13):
                    with self.subTest(p=p,q=q,n=n):
                        vals=[pcs(n,p,q,lo+(hi-lo)*F(i,5)) for i in range(6)]
                        self.assertEqual(vals,sorted(vals))

    def test_thresholds(self):
        p,q=F(7,200),F(161,2000)
        for j,n0 in [(F(0),147),(p*q,139),(p/2,99),(p,50)]:
            n,prev,at=minimum_budget(p,q,j)
            self.assertEqual(n,n0)
            self.assertEqual(prev,pcs(n-1,p,q,j))
            self.assertEqual(at,pcs(n,p,q,j))
            self.assertLess(prev,F(19,20))
            self.assertGreaterEqual(at,F(19,20))

    def test_invalid(self):
        for args in [(1,'0.2','0.4','0.3'),(-1,'0.2','0.4','0.1'),(1,'0.8','0.9','0.1')]:
            with self.assertRaises(ValueError): pcs(*args)

if __name__=='__main__': unittest.main()
