"""
Steps 3-4: run the Shor circuit and save every run in the format Part 4 asks for
(date, backend, job ID, shots, a, full counts) plus a histogram.

Execution follows the IBM Quantum tutorial "Shor's algorithm"
(https://quantum.cloud.ibm.com/docs/en/tutorials/shors-algorithm): transpile with
generate_preset_pass_manager(optimization_level=2), run with SamplerV2, read counts
from result[0].data.out. Hardware options (dynamical decoupling "XpXm", gate
twirling) are the tutorial's.

  # Step 3: simulators (free, no queue, no QPU time)
  python -m quantum.run_shor sim --a 2                          # ideal, noise-free
  python -m quantum.run_shor sim --a 2 --noisy ibm_marrakesh    # copies that device's noise

  # Step 4: real hardware (uses QPU time from your 10 min / 28 days)
  python -m quantum.run_shor hardware --a 2 --backend ibm_marrakesh
  python -m quantum.run_shor status                             # check queued jobs
  python -m quantum.run_shor retrieve <JOB_ID>                  # save results once done

Output: results/<run>.json and figures/<run>.png. Hardware job IDs are also logged in
results/jobs.json the moment they are submitted, so a closed window loses nothing.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from qiskit.transpiler import generate_preset_pass_manager

from .shor_circuit import N, SUPPORTED_A, build_shor_circuit

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
JOB_LOG = RESULTS / "jobs.json"
M = 8  # counting qubits


# Saving

def expected_peaks(a: int) -> list[int]:
    r = next(r for r in range(1, N) if pow(a, r, N) == 1)
    return [k * (2**M) // r for k in range(r)]


def save_run(name: str, *, a: int, backend: str, kind: str, shots: int, counts: dict[str, int],
             job_id: str | None = None, extra: dict | None = None) -> Path:
    RESULTS.mkdir(exist_ok=True)
    record = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,                      # "simulator-ideal", "simulator-noisy" or "hardware"
        "backend": backend,
        "job_id": job_id,
        "N": N,
        "a": a,
        "m": M,
        "shots": shots,
        "expected_peaks": expected_peaks(a),
        "counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])),  # bitstring -> shots
        **(extra or {}),
    }
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def plot_histogram(name: str, title: str, a: int, counts: dict[str, int], shots: int) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    FIGURES.mkdir(exist_ok=True)
    ys = [0] * 2**M
    for bits, c in counts.items():
        ys[int(bits, 2)] += c
    peaks = set(expected_peaks(a))
    colors = ["#1f6feb" if y in peaks else "#9aa4b2" for y in range(2**M)]

    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.bar(range(2**M), [c / shots for c in ys], width=1.0, color=colors)
    ax.set_xlim(-2, 2**M + 1)
    ax.set_xticks(range(0, 2**M + 1, 32))
    ax.set_xlabel("measured outcome y  (phase = y / 256)")
    ax.set_ylabel("fraction of shots")
    ax.set_title(title)
    for p in sorted(peaks):
        ax.annotate(f"{p}", (p, ys[p] / shots), ha="center", va="bottom", fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    out = FIGURES / f"{name}.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out


def summarize(a: int, counts: dict[str, int], shots: int) -> None:
    peaks = expected_peaks(a)
    in_peaks = sum(c for b, c in counts.items() if int(b, 2) in peaks)
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:8]
    print(f"  shots on expected peaks {peaks}: {in_peaks}/{shots} = {in_peaks / shots:.1%}")
    print(f"  distinct outcomes seen: {len(counts)}")
    print("  top outcomes: " + ", ".join(f"y={int(b, 2)}:{c}" for b, c in top))


# Step 3: simulators

def run_sim(a: int, shots: int, noisy_backend: str | None, seed: int | None) -> None:
    from qiskit_aer import AerSimulator
    from qiskit_ibm_runtime import SamplerV2 as Sampler

    qc = build_shor_circuit(a)
    if noisy_backend:
        from .ibm_connect import get_backend

        real = get_backend(noisy_backend)
        sim = AerSimulator.from_backend(real)
        kind, label, name = "simulator-noisy", f"AerSimulator noise model of {real.name}", f"a{a}_sim_noisy_{real.name}"
    else:
        sim = AerSimulator()
        kind, label, name = "simulator-ideal", "AerSimulator (ideal)", f"a{a}_sim_ideal"
    if seed is not None:
        sim.set_options(seed_simulator=seed)

    isa = generate_preset_pass_manager(optimization_level=2, backend=sim).run(qc)
    ops = isa.count_ops()
    two_q = sum(v for k, v in ops.items() if k in ("cz", "ecr", "cx"))
    if noisy_backend:
        print(f"a = {a} on {label}: compiled for the device, depth {isa.depth()}, {two_q} two-qubit gates, {shots} shots")
    else:
        print(f"a = {a} on {label}: gates simulated exactly, no hardware compilation, {shots} shots")
        two_q = None

    counts = Sampler(mode=sim).run([isa], shots=shots).result()[0].data.out.get_counts()
    summarize(a, counts, shots)
    path = save_run(name, a=a, backend=label, kind=kind, shots=shots, counts=counts,
                    extra={"transpiled_depth": isa.depth(), "two_qubit_gates": two_q, "seed": seed})
    fig = plot_histogram(name, f"N = 15, a = {a}: {label}, {shots} shots", a, counts, shots)
    print(f"  saved {path.relative_to(ROOT)} and {fig.relative_to(ROOT)}")


# Step 4: hardware

def _log_job(entry: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    jobs = json.loads(JOB_LOG.read_text(encoding="utf-8")) if JOB_LOG.exists() else []
    jobs = [j for j in jobs if j["job_id"] != entry["job_id"]] + [entry]
    JOB_LOG.write_text(json.dumps(jobs, indent=2) + "\n", encoding="utf-8")


def run_hardware(a: int, shots: int, backend_name: str | None) -> None:
    from qiskit_ibm_runtime import SamplerV2 as Sampler

    from .ibm_connect import get_backend

    backend = get_backend(backend_name)
    qc = build_shor_circuit(a)
    isa = generate_preset_pass_manager(optimization_level=2, backend=backend).run(qc)
    ops = isa.count_ops()
    two_q = sum(v for k, v in ops.items() if k in ("cz", "ecr", "cx"))

    sampler = Sampler(mode=backend)
    sampler.options.dynamical_decoupling.enable = True
    sampler.options.dynamical_decoupling.sequence_type = "XpXm"
    sampler.options.twirling.enable_gates = True
    sampler.options.environment.job_tags = ["math5248", f"shor_a{a}"]

    job = sampler.run([isa], shots=shots)
    entry = {
        "job_id": job.job_id(), "a": a, "backend": backend.name, "shots": shots,
        "submitted": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "transpiled_depth": isa.depth(), "two_qubit_gates": two_q,
    }
    _log_job(entry)
    print(f"Submitted a = {a} to {backend.name}: job ID {job.job_id()}  (logged in {JOB_LOG.relative_to(ROOT)})")
    print(f"Check later with:  python -m quantum.run_shor retrieve {job.job_id()}")


def retrieve(job_id: str) -> None:
    from .ibm_connect import get_service

    job = get_service().job(job_id)
    status = str(job.status())
    print(f"Job {job_id}: {status}")
    if status not in ("DONE", "JobStatus.DONE"):
        return
    jobs = json.loads(JOB_LOG.read_text(encoding="utf-8")) if JOB_LOG.exists() else []
    info = next((j for j in jobs if j["job_id"] == job_id), {})
    a = info.get("a") or int(next(t for t in job.tags if t.startswith("shor_a"))[6:])
    result = job.result()
    counts = result[0].data.out.get_counts()
    shots = sum(counts.values())
    backend = job.backend().name
    usage = job.usage() if hasattr(job, "usage") else None
    summarize(a, counts, shots)
    name = f"a{a}_hw_{backend}_{job_id[:8]}"
    path = save_run(name, a=a, backend=backend, kind="hardware", shots=shots, counts=counts, job_id=job_id,
                    extra={k: info[k] for k in ("submitted", "transpiled_depth", "two_qubit_gates") if k in info}
                    | ({"qpu_seconds": usage} if usage is not None else {}))
    fig = plot_histogram(name, f"N = 15, a = {a}: {backend} (job {job_id[:8]}), {shots} shots", a, counts, shots)
    print(f"  saved {path.relative_to(ROOT)} and {fig.relative_to(ROOT)}")


def status() -> None:
    from .ibm_connect import get_service

    if not JOB_LOG.exists():
        print("No hardware jobs logged yet.")
        return
    service = get_service()
    for j in json.loads(JOB_LOG.read_text(encoding="utf-8")):
        print(f"  a={j['a']:<3} {j['backend']:15s} {j['job_id']}  {service.job(j['job_id']).status()}")



def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sim", help="run on a local simulator (step 3)")
    s.add_argument("--a", type=int, default=2, choices=SUPPORTED_A)
    s.add_argument("--shots", type=int, default=1024)
    s.add_argument("--noisy", metavar="BACKEND", help="use this IBM device's noise model")
    s.add_argument("--seed", type=int, help="fix the simulator's random seed")

    h = sub.add_parser("hardware", help="submit to a real IBM device (step 4)")
    h.add_argument("--a", type=int, default=2, choices=SUPPORTED_A)
    h.add_argument("--shots", type=int, default=1024)
    h.add_argument("--backend", help="device name (default: least busy)")

    r = sub.add_parser("retrieve", help="save results of a finished hardware job")
    r.add_argument("job_id")

    sub.add_parser("status", help="status of all logged hardware jobs")

    args = ap.parse_args()
    if args.cmd == "sim":
        run_sim(args.a, args.shots, args.noisy, args.seed)
    elif args.cmd == "hardware":
        run_hardware(args.a, args.shots, args.backend)
    elif args.cmd == "retrieve":
        retrieve(args.job_id)
    else:
        status()


if __name__ == "__main__":
    main()
