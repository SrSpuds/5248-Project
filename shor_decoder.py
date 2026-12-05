"""
Program #1: Shor results decoder (design doc Part 5).

Turns the raw counts of each run into factoring attempts and measures how often
each backend leads to a correct factorization of N.

For each measured outcome y (m counting qubits):
  1. phase      phi = y / 2^m
  2. candidate  r = denominator of the closest fraction to phi with denominator <= N
                (continued fractions: fractions.Fraction.limit_denominator)
  3. validate   a^r ≡ 1 (mod N)?
  4. factor     if r is even and a^(r/2) ≢ -1 (mod N):
                gcd(a^(r/2) - 1, N) and gcd(a^(r/2) + 1, N); success if a factor is
                strictly between 1 and N

Headline metric: success rate = (shots whose outcome led to a correct factorization)
                                / (total shots)
Optional extension (Part 5): when r fails, also try 2r and 3r ("ext" columns).

Usage:
  python shor_decoder.py                                  # every run in results/
  python shor_decoder.py results/a2_hw_*.json             # chosen runs
  python shor_decoder.py --table results/a2_hw_ibm_marrakesh_dca867sa.json   # full per-y table

Writes:
  results/decoded/<run>.csv    per-outcome table (y | shots | phase | r | valid | factors)
  results/success_rates.csv    one row per run, simulator and hardware side by side
  results/factors.json         factoring attempts from the hardware runs, read by
                               `python -m rsa_lock unlock --factors results/factors.json`
  figures/compare_a<a>.png     ideal / noisy-sim / hardware histograms side by side
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from fractions import Fraction
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
KIND_ORDER = {"simulator-ideal": 0, "simulator-noisy": 1, "hardware": 2}


# --------------------------------------------------------------------------- #
# Decoding one outcome
# --------------------------------------------------------------------------- #

@dataclass
class Attempt:
    y: int
    shots: int
    phase: Fraction
    r: int                      # candidate order from continued fractions
    valid: bool                 # a^r ≡ 1 (mod N)
    factors: tuple[int, int] | None
    note: str                   # why it failed, if it did
    r_ext: int | None = None    # order found by the 2r / 3r extension
    factors_ext: tuple[int, int] | None = None

    @property
    def success(self) -> bool:
        return self.factors is not None

    @property
    def success_ext(self) -> bool:
        return self.factors is not None or self.factors_ext is not None


def factors_from_order(a: int, r: int, N: int) -> tuple[tuple[int, int] | None, str]:
    """Step 4. Returns ((p, q), "") on success, or (None, reason)."""
    if r % 2:
        return None, "r is odd"
    x = pow(a, r // 2, N)
    if x == N - 1:
        return None, f"a^(r/2) = -1 (mod {N})"
    candidates = {gcd(x - 1, N), gcd(x + 1, N)}
    nontrivial = sorted(f for f in candidates if 1 < f < N)
    if not nontrivial:
        return None, "gcds are trivial"
    p = nontrivial[0]
    return (p, N // p), ""


def decode_outcome(y: int, shots: int, a: int, N: int, m: int) -> Attempt:
    phase = Fraction(y, 2**m)                       # exact y / 2^m
    r = phase.limit_denominator(N).denominator      # continued fractions
    if y == 0:
        return Attempt(y, shots, phase, r, False, None, "phase 0: no information")
    valid = pow(a, r, N) == 1
    if valid:
        f, note = factors_from_order(a, r, N)
    else:
        f, note = None, f"a^{r} = {pow(a, r, N)} != 1 (mod {N})"
    att = Attempt(y, shots, phase, r, valid, f, note)

    if not att.success:                             # extension: try 2r, 3r
        for k in (2, 3):
            if pow(a, k * r, N) == 1:
                f_ext, _ = factors_from_order(a, k * r, N)
                if f_ext:
                    att.r_ext, att.factors_ext = k * r, f_ext
                    break
    return att


# --------------------------------------------------------------------------- #
# Decoding one run
# --------------------------------------------------------------------------- #

@dataclass
class Run:
    path: Path
    data: dict
    attempts: list[Attempt]

    @property
    def name(self) -> str:
        return self.path.stem

    @property
    def shots(self) -> int:
        return sum(at.shots for at in self.attempts)

    def rate(self, ext: bool = False) -> float:
        good = sum(at.shots for at in self.attempts if (at.success_ext if ext else at.success))
        return good / self.shots

    def factors_found(self) -> set[tuple[int, int]]:
        return {at.factors for at in self.attempts if at.factors}


def decode_run(path: Path) -> Run:
    data = json.loads(path.read_text(encoding="utf-8"))
    N, a, m = int(data["N"]), int(data["a"]), int(data["m"])
    attempts = [decode_outcome(int(bits, 2), int(c), a, N, m) for bits, c in data["counts"].items()]
    attempts.sort(key=lambda at: (-at.shots, at.y))
    return Run(path, data, attempts)


def decode_counts(counts: dict[int, int], a: int, N: int = 15, m: int = 8) -> tuple[list[Attempt], float]:
    """Decode made-up counts {y: shots} directly (used by the tests)."""
    attempts = [decode_outcome(y, c, a, N, m) for y, c in counts.items()]
    total = sum(counts.values())
    return attempts, sum(at.shots for at in attempts if at.success) / total


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #

def fmt_factors(f: tuple[int, int] | None) -> str:
    return f"{f[0]} x {f[1]}" if f else "-"


def print_table(run: Run, limit: int | None = 20) -> None:
    d = run.data
    print(f"\n{run.name}   ({d['kind']}, {d['backend']}, job {d.get('job_id') or '-'}, N={d['N']}, a={d['a']})")
    print(f"  {'y':>4} {'shots':>6} {'phase':>9} {'r':>3} {'valid':>6}  {'factors':<8} note")
    rows = run.attempts if limit is None else run.attempts[:limit]
    for at in rows:
        ext = f" [ext: r={at.r_ext} -> {fmt_factors(at.factors_ext)}]" if at.factors_ext else ""
        print(f"  {at.y:>4} {at.shots:>6} {str(at.phase):>9} {at.r:>3} {'yes' if at.valid else 'no':>6}  "
              f"{fmt_factors(at.factors):<8} {at.note}{ext}")
    if limit is not None and len(run.attempts) > limit:
        print(f"  ... {len(run.attempts) - limit} more outcomes (see results/decoded/{run.name}.csv)")
    print(f"  success rate: {run.rate():.1%}   with 2r/3r extension: {run.rate(ext=True):.1%}")


def write_csv(run: Run) -> Path:
    out_dir = RESULTS / "decoded"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{run.name}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["y", "shots", "phase", "phase_decimal", "candidate_r", "valid", "factors", "note",
                    "ext_r", "ext_factors"])
        for at in run.attempts:
            w.writerow([at.y, at.shots, str(at.phase), f"{float(at.phase):.6f}", at.r, at.valid,
                        fmt_factors(at.factors) if at.factors else "", at.note,
                        at.r_ext or "", fmt_factors(at.factors_ext) if at.factors_ext else ""])
    return path


def write_summary(runs: list[Run]) -> Path:
    path = RESULTS / "success_rates.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["run", "kind", "backend", "job_id", "N", "a", "shots", "success_shots",
                    "success_rate", "success_rate_with_ext", "factors_found"])
        for run in runs:
            d = run.data
            w.writerow([run.name, d["kind"], d["backend"], d.get("job_id") or "", d["N"], d["a"], run.shots,
                        round(run.rate() * run.shots), f"{run.rate():.4f}", f"{run.rate(ext=True):.4f}",
                        "; ".join(fmt_factors(p) for p in sorted(run.factors_found()))])
    return path


def write_factors(runs: list[Run]) -> Path | None:
    """factors.json for rsa_lock: every attempt from the hardware runs, most-shots first."""
    hw = [r for r in runs if r.data["kind"] == "hardware"]
    if not hw:
        return None
    Ns = {r.data["N"] for r in hw}
    if len(Ns) != 1:
        raise ValueError(f"hardware runs are for different N: {Ns}")
    attempts = []
    for run in hw:
        for at in run.attempts:
            attempts.append({
                "run": run.name, "job_id": run.data.get("job_id"), "backend": run.data["backend"],
                "a": run.data["a"], "y": at.y, "shots": at.shots, "phase": str(at.phase), "r": at.r,
                "factors": list(at.factors) if at.factors else None,
            })
    attempts.sort(key=lambda row: (row["factors"] is None, -row["shots"]))
    record = {
        "N": Ns.pop(),
        "source": "Program #1 (shor_decoder.py) on IBM hardware runs",
        "runs": [{"run": r.name, "job_id": r.data.get("job_id"), "a": r.data["a"],
                  "success_rate": round(r.rate(), 4)} for r in hw],
        "attempts": attempts,
    }
    path = RESULTS / "factors.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def plot_comparison(runs: list[Run]) -> list[Path]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIGURES.mkdir(exist_ok=True)
    out = []
    for a in sorted({r.data["a"] for r in runs}):
        group = sorted((r for r in runs if r.data["a"] == a), key=lambda r: KIND_ORDER.get(r.data["kind"], 9))
        if len(group) < 2:
            continue
        m = group[0].data["m"]
        fig, axes = plt.subplots(len(group), 1, figsize=(10, 2.3 * len(group)), sharex=True)
        for ax, run in zip(axes, group):
            ys = [0] * 2**m
            ok = set()
            for at in run.attempts:
                ys[at.y] += at.shots
                if at.success:
                    ok.add(at.y)
            colors = ["#1f6feb" if y in ok else "#9aa4b2" for y in range(2**m)]
            ax.bar(range(2**m), [c / run.shots for c in ys], width=1.0, color=colors)
            label = run.data["kind"].replace("-", " ") + (f" ({run.data['backend']})" if "ideal" not in run.data["kind"] else "")
            ax.set_title(f"{label}: success rate {run.rate():.1%}", fontsize=10, loc="left")
            ax.set_ylabel("fraction")
            ax.spines[["top", "right"]].set_visible(False)
        axes[-1].set_xticks(range(0, 2**m + 1, 32))
        axes[-1].set_xlabel("measured outcome y   (blue = outcome that led to factors 3 x 5)")
        fig.suptitle(f"N = 15, a = {a}: simulator vs hardware", fontsize=12)
        fig.tight_layout()
        path = FIGURES / f"compare_a{a}.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        out.append(path)
    return out


# --------------------------------------------------------------------------- #

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*", help="run files (default: every run in results/)")
    ap.add_argument("--table", action="store_true", help="print every outcome, not just the top 20")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args()

    paths = [Path(p) for p in args.runs] or sorted(
        p for p in RESULTS.glob("*.json") if p.name not in ("jobs.json", "factors.json"))
    runs = sorted((decode_run(p) for p in paths),
                  key=lambda r: (r.data["a"], KIND_ORDER.get(r.data["kind"], 9), r.name))

    for run in runs:
        print_table(run, limit=None if args.table else 12)
        write_csv(run)

    print("\nSuccess rate (shots leading to a correct factorization / total shots)")
    print(f"  {'a':>2}  {'ideal sim':>10} {'noisy sim':>10} {'hardware':>10}   factors found on hardware")
    for a in sorted({r.data["a"] for r in runs}):
        cells = {}
        for r in runs:
            if r.data["a"] == a:
                cells.setdefault(r.data["kind"], r)
        hw = cells.get("hardware")
        row = [f"{cells[k].rate():.1%}" if k in cells else "-" for k in ("simulator-ideal", "simulator-noisy", "hardware")]
        found = ", ".join(fmt_factors(p) for p in sorted(hw.factors_found())) if hw else "-"
        print(f"  {a:>2}  {row[0]:>10} {row[1]:>10} {row[2]:>10}   {found}")

    print(f"\nWrote {write_summary(runs).relative_to(ROOT)} and per-run tables in results/decoded/")
    fpath = write_factors(runs)
    if fpath:
        print(f"Wrote {fpath.relative_to(ROOT)} (hardware attempts, for rsa_lock unlock)")
    if not args.no_plots:
        for p in plot_comparison(runs):
            print(f"Wrote {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
