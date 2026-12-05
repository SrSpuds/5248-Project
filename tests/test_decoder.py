"""Checks for Program #1 using the made-up ideal counts from design doc Part 5.

Run:  python -m unittest discover -s tests -v
"""

import unittest

from shor_decoder import decode_counts, decode_outcome, factors_from_order


class TestDecoder(unittest.TestCase):
    def test_ideal_a2(self):
        attempts, rate = decode_counts({0: 256, 64: 256, 128: 256, 192: 256}, a=2)
        by_y = {at.y: at for at in attempts}
        self.assertEqual((by_y[64].r, by_y[64].factors), (4, (3, 5)))
        self.assertEqual((by_y[192].r, by_y[192].factors), (4, (3, 5)))
        self.assertEqual(by_y[128].r, 2)
        self.assertFalse(by_y[128].valid)          # 2^2 = 4 ≢ 1
        self.assertIsNone(by_y[0].factors)         # no information
        self.assertAlmostEqual(rate, 0.5)

    def test_ideal_a4(self):
        attempts, rate = decode_counts({0: 512, 128: 512}, a=4)
        at = next(x for x in attempts if x.y == 128)
        self.assertEqual((at.r, at.valid, at.factors), (2, True, (3, 5)))
        self.assertAlmostEqual(rate, 0.5)

    def test_extension_recovers_128_for_a2(self):
        at = decode_outcome(128, 1, a=2, N=15, m=8)
        self.assertEqual((at.r_ext, at.factors_ext), (4, (3, 5)))

    def test_failure_case_a14(self):
        f, note = factors_from_order(14, 2, 15)
        self.assertIsNone(f)
        self.assertIn("-1", note)

    def test_near_peak_rounds_to_quarter(self):
        self.assertEqual(decode_outcome(66, 1, a=2, N=15, m=8).factors, (3, 5))

    def test_worked_examples_part_1_5(self):
        self.assertEqual(factors_from_order(7, 4, 15)[0], (3, 5))
        self.assertEqual(factors_from_order(11, 2, 15)[0], (3, 5))
        self.assertEqual(factors_from_order(2, 6, 21)[0], (3, 7))


if __name__ == "__main__":
    unittest.main()
