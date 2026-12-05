"""
Read the factors of N from Program #1's output file.

Part 6, step 3 says p and q should come from Program #1's output, not be
typed in by hand. Have Program #1 write a json file in any of these shapes:

    {"N": 15, "p": 3, "q": 5}

    {"N": 15, "factors": [3, 5]}

    {"N": 15, "attempts": [                       # e.g. one row per outcome y
        {"y": 0,  "shots": 250, "factors": null},
        {"y": 64, "shots": 260, "factors": [3, 5]},
        ...
    ]}

With "attempts" (or "results"), the first row with two nontrivial factors is used.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Factors:
    N: int
    p: int
    q: int
    source: str  # where the factors came from, for the printout


def _check(N: int, p: int, q: int, source: str) -> Factors:
    p, q = sorted((int(p), int(q)))
    if not (1 < p < N and 1 < q < N):
        raise ValueError(f"{source}: factors {p}, {q} are trivial for N = {N}")
    if p * q != N:
        raise ValueError(f"{source}: {p} x {q} = {p * q}, not N = {N}")
    return Factors(N=N, p=p, q=q, source=source)


def from_values(N: int, p: int, q: int) -> Factors:
    """Factors given directly on the command line (manual, for testing only)."""
    return _check(N, p, q, "typed in by hand")


def load(path: str | Path, expected_N: int | None = None) -> Factors:
    """Load and check factors from a Program #1 output file."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    source = str(path)

    N = data.get("N", expected_N)
    if N is None:
        raise ValueError(f"{source}: no 'N' in file")
    N = int(N)
    if expected_N is not None and N != expected_N:
        raise ValueError(f"{source}: file is for N = {N}, but the vault uses N = {expected_N}")

    if "p" in data and "q" in data:
        return _check(N, data["p"], data["q"], source)

    if "factors" in data and data["factors"]:
        return _check(N, *data["factors"][:2], source)

    for key in ("attempts", "results"):
        for row in data.get(key, []) or []:
            pair = row.get("factors")
            if pair and len(pair) >= 2:
                try:
                    return _check(N, pair[0], pair[1], f"{source} (outcome y = {row.get('y', '?')})")
                except ValueError:
                    continue
        if key in data:
            raise ValueError(f"{source}: no row in '{key}' has a valid factorization of {N}")

    raise ValueError(f"{source}: expected 'p'/'q', 'factors', or 'attempts' (see rsa_lock/factors.py)")
