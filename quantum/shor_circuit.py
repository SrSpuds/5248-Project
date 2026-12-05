"""
Step 2: build the order-finding (phase-estimation) circuit for N = 15.

Adapted from the IBM Quantum tutorial "Shor's algorithm"
(https://quantum.cloud.ibm.com/docs/en/tutorials/shors-algorithm):
the 8-qubit counting register "C", the 4-qubit target register "T", the
classical register "out", the SWAP-based M_2 / M_4 gates and the repeated-squaring
helper a2kmodN all follow that tutorial. Changes from the tutorial:
  * multiply-by-b gates for every b that appears for a = 2, 4, 7, 8, 11, 13, 14
    (the extra ones use the SWAP and X construction from the Qiskit Textbook's
    Shor chapter), so the optional runs in Part 4 use the same code;
  * QFTGate(...).inverse() replaces the deprecated QFT(..., inverse=True).

Usage:
  python -m quantum.shor_circuit --a 2                       # build, check gates, simulate
  python -m quantum.shor_circuit --a 2 --draw                # also save figures/circuit_a2.png
  python -m quantum.shor_circuit --a 2 --backend ibm_marrakesh   # also show hardware depth
"""

from __future__ import annotations

import argparse
from math import floor, gcd, log
from pathlib import Path

from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit.library import QFTGate
from qiskit.quantum_info import Statevector

N = 15
SUPPORTED_A = (2, 4, 7, 8, 11, 13, 14)


# Multiply-by-b mod 15 on 4 qubits (qubit 0 = least significant bit)

def mult_mod15(b: int) -> QuantumCircuit:
    """Gate that sends |x> to |b*x mod 15> for every x coprime to 15.

    Multiplying by 2 mod 15 is a cyclic left shift of the 4 bits (because 16 ≡ 1),
    so it is just SWAPs. Multiplying by 14 ≡ -1 sends x to 15 - x, which flips all 4
    bits. Every other b is a shift followed (if needed) by that flip:
      2 = shift 1   4 = shift 2   8 = shift 3
      13 = -2       11 = -4       7 = -8        14 = -1
    """
    if b not in (2, 4, 7, 8, 11, 13, 14):
        raise ValueError(f"no multiply-by-{b} mod 15 gate")
    qc = QuantumCircuit(4, name=f"M_{b}")
    if b in (2, 13):              # shift left by 1 (tutorial's M2mod15)
        qc.swap(2, 3)
        qc.swap(1, 2)
        qc.swap(0, 1)
    if b in (7, 8):               # shift left by 3 = shift right by 1
        qc.swap(0, 1)
        qc.swap(1, 2)
        qc.swap(2, 3)
    if b in (4, 11):              # shift left by 2 (tutorial's M4mod15)
        qc.swap(1, 3)
        qc.swap(0, 2)
    if b in (7, 11, 13, 14):      # negate: x -> 15 - x
        qc.x(range(4))
    return qc


def check_gate(b: int) -> None:
    """Simulate the gate on every x in Z_15^* and confirm it gives b*x mod 15."""
    gate = mult_mod15(b)
    for x in range(1, N):
        if gcd(x, N) != 1:
            continue
        out = Statevector.from_int(x, 16).evolve(gate)
        got = int(max(range(16), key=lambda i: abs(out[i])))
        if got != (b * x) % N:
            raise AssertionError(f"M_{b}|{x}> gave |{got}>, expected |{b * x % N}>")


def a2kmodN(a: int, k: int, n: int) -> int:
    """a^(2^k) mod n by repeated squaring (tutorial helper)."""
    for _ in range(k):
        a = (a * a) % n
    return a


# The phase-estimation circuit

def build_shor_circuit(a: int, n: int = N, measure: bool = True) -> QuantumCircuit:
    """Order finding for a mod n (n = 15). 8 counting qubits, 4 target qubits."""
    if n != 15:
        raise ValueError("these SWAP-based gates are for N = 15 only")
    if a not in SUPPORTED_A:
        raise ValueError(f"a must be one of {SUPPORTED_A} (gcd(a, 15) = 1, a != 1)")

    num_target = floor(log(n - 1, 2)) + 1       # 4
    num_control = 2 * num_target                # 8 counting qubits -> outcomes 0..255

    control = QuantumRegister(num_control, name="C")
    target = QuantumRegister(num_target, name="T")
    output = ClassicalRegister(num_control, name="out")
    qc = QuantumCircuit(control, target, output, name=f"shor_N{n}_a{a}")

    qc.x(target[0])                             # target starts in |1>

    for k, qubit in enumerate(control):
        qc.h(qubit)
        b = a2kmodN(a, k, n)                    # controlled multiply by a^(2^k)
        if b != 1:                              # multiplying by 1 does nothing
            qc.compose(mult_mod15(b).to_gate().control(), [qubit, *target], inplace=True)

    qc.compose(QFTGate(num_control).inverse(), control, inplace=True)

    if measure:
        qc.measure(control, output)
    return qc


def ideal_distribution(a: int) -> dict[int, float]:
    """Exact outcome probabilities y -> P(y) from the statevector (no sampling noise)."""
    qc = build_shor_circuit(a, measure=False)
    probs = Statevector(qc).probabilities_dict(qargs=list(range(8)))
    return {int(bits, 2): p for bits, p in probs.items() if p > 1e-9}


# Command line

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", type=int, default=2, choices=SUPPORTED_A)
    ap.add_argument("--draw", action="store_true", help="save figures/circuit_a<a>.png")
    ap.add_argument("--backend", help="transpile for this IBM backend and report its depth (needs network)")
    args = ap.parse_args()
    a = args.a

    powers = [a2kmodN(a, k, N) for k in range(8)]
    for b in set(powers) - {1}:
        check_gate(b)
    print(f"a = {a}: a^(2^k) mod 15 for k = 0..7 -> {powers}")
    print(f"  multiply-by-b gates used: {sorted(set(powers) - {1})}  (each checked on all x in Z_15^*)")

    qc = build_shor_circuit(a)
    print(f"  logical circuit: {qc.num_qubits} qubits, depth {qc.depth()}, ops {dict(qc.count_ops())}")

    dist = ideal_distribution(a)
    peaks = ", ".join(f"y={y} (phase {y}/256 = {y/256:g}) p={p:.3f}" for y, p in sorted(dist.items()))
    print(f"  ideal outcomes:  {peaks}")

    if args.draw:
        Path("figures").mkdir(exist_ok=True)
        out = Path("figures") / f"circuit_a{a}.png"
        qc.draw("mpl", fold=-1).savefig(out, dpi=150, bbox_inches="tight")
        print(f"  circuit diagram saved to {out}")

    if args.backend:
        from qiskit.transpiler import generate_preset_pass_manager
        from .ibm_connect import get_backend

        backend = get_backend(args.backend)
        isa = generate_preset_pass_manager(optimization_level=2, backend=backend).run(qc)
        ops = isa.count_ops()
        print(f"  transpiled for {backend.name}: depth {isa.depth()}, "
              f"2-qubit gates {sum(v for k, v in ops.items() if k in ('cz', 'ecr', 'cx'))}, ops {dict(ops)}")


if __name__ == "__main__":
    main()
