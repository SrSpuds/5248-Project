"""
Toy RSA math

The rest of the `rsa_lock` package packs, encrypts, stores and runs the hidden
program. Every RSA calculation goes through the four functions below, so the
attack (factors -> phi -> d -> secret) is carried out entirely by this module.

Modular exponentiation and the modular inverse are written out by hand
(square-and-multiply and the extended Euclidean algorithm) rather than
delegated to Python's built-in pow, so each step can be shown in the demo.

Tests:   python -m unittest tests.test_rsa_toy -v
"""

from __future__ import annotations


def _mod_pow(base: int, exp: int, mod: int) -> int:
    """Return base^exp mod `mod` by square-and-multiply (right-to-left binary method)."""
    if mod <= 0:
        raise ValueError("modulus must be positive")
    if exp < 0:
        raise ValueError("exponent must be non-negative")
    result = 1 % mod
    base %= mod
    while exp > 0:
        if exp & 1:                     # current low bit is 1: multiply it in
            result = result * base % mod
        base = base * base % mod        # square for the next bit
        exp >>= 1
    return result


def _extended_gcd(a: int, b: int) -> tuple[int, int, int]:
    """Return (g, x, y) with g = gcd(a, b) and a*x + b*y = g (iterative extended Euclid)."""
    old_r, r = a, b
    old_x, x = 1, 0
    old_y, y = 0, 1
    while r != 0:
        quotient = old_r // r
        old_r, r = r, old_r - quotient * r
        old_x, x = x, old_x - quotient * x
        old_y, y = y, old_y - quotient * y
    return old_r, old_x, old_y


def rsa_encrypt(m: int, e: int, N: int) -> int:
    """Part 6, step 2. Return c = m^e mod N, for 0 <= m < N.

    Examples: rsa_encrypt(2, 3, 15) == 8, rsa_encrypt(7, 3, 15) == 13,
              rsa_encrypt(4, 5, 21) == 16
    """
    if not 0 <= m < N:
        raise ValueError(f"message {m} is outside [0, {N})")
    return _mod_pow(m, e, N)


def compute_phi(p: int, q: int) -> int:
    """Part 6, step 3. Return Euler's phi of N = p*q for distinct primes p, q.

    phi(pq) = (p - 1)(q - 1), since exactly the multiples of p or q in [1, pq]
    share a factor with N.

    Examples: compute_phi(3, 5) == 8, compute_phi(3, 7) == 12
    """
    if p < 2 or q < 2:
        raise ValueError(f"factors must be at least 2 (got {p}, {q})")
    if p == q:
        raise ValueError(f"p and q must be distinct (got {p} twice)")
    return (p - 1) * (q - 1)


def private_exponent(e: int, phi: int) -> int:
    """Part 6, step 4. Return d with e*d ≡ 1 (mod phi), with 0 < d < phi.

    Uses the extended Euclidean algorithm: it finds x, y with e*x + phi*y = 1,
    so x is the inverse of e mod phi. Raises ValueError if gcd(e, phi) != 1,
    since then no inverse exists.

    Examples: private_exponent(3, 8) == 3, private_exponent(5, 12) == 5
    """
    if phi < 2:
        raise ValueError(f"phi must be at least 2 (got {phi})")
    g, x, _ = _extended_gcd(e % phi, phi)
    if g != 1:
        raise ValueError(f"e = {e} has no inverse mod phi = {phi} (gcd = {g})")
    return x % phi


def rsa_decrypt(c: int, d: int, N: int) -> int:
    """Part 6, step 5. Return m = c^d mod N.

    Examples: rsa_decrypt(8, 3, 15) == 2, rsa_decrypt(13, 3, 15) == 7,
              rsa_decrypt(16, 5, 21) == 4
    """
    if not 0 <= c < N:
        raise ValueError(f"ciphertext {c} is outside [0, {N})")
    return _mod_pow(c, d, N)
