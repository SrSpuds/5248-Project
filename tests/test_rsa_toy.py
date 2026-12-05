"""Checks for rsa_toy.py, using the values listed in design doc Part 6.

Run:  python -m unittest discover -s tests -v
"""

import unittest

from rsa_lock import rsa_toy


class TestRsaToy(unittest.TestCase):
    def test_phi(self):
        self.assertEqual(rsa_toy.compute_phi(3, 5), 8)
        self.assertEqual(rsa_toy.compute_phi(3, 7), 12)

    def test_private_exponent(self):
        self.assertEqual(rsa_toy.private_exponent(3, 8), 3)    # 3*3 = 9 ≡ 1 mod 8
        self.assertEqual(rsa_toy.private_exponent(5, 12), 5)   # 25 ≡ 1 mod 12
        self.assertEqual(rsa_toy.private_exponent(7, 40), 23)  # 161 ≡ 1 mod 40

    def test_no_inverse(self):
        with self.assertRaises(ValueError):
            rsa_toy.private_exponent(2, 8)

    def test_encrypt(self):
        self.assertEqual(rsa_toy.rsa_encrypt(2, 3, 15), 8)
        self.assertEqual(rsa_toy.rsa_encrypt(7, 3, 15), 13)
        self.assertEqual(rsa_toy.rsa_encrypt(4, 5, 21), 16)
        self.assertEqual(rsa_toy.rsa_encrypt(9, 3, 15), 9)     # a fixed point

    def test_decrypt(self):
        self.assertEqual(rsa_toy.rsa_decrypt(8, 3, 15), 2)
        self.assertEqual(rsa_toy.rsa_decrypt(13, 3, 15), 7)
        self.assertEqual(rsa_toy.rsa_decrypt(16, 5, 21), 4)

    def test_round_trip_all_messages(self):
        for N, e, p, q in [(15, 3, 3, 5), (21, 5, 3, 7)]:
            d = rsa_toy.private_exponent(e, rsa_toy.compute_phi(p, q))
            for m in range(N):
                self.assertEqual(rsa_toy.rsa_decrypt(rsa_toy.rsa_encrypt(m, e, N), d, N), m)


if __name__ == "__main__":
    unittest.main()
