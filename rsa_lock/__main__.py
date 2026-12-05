"""
Command line:

  python -m rsa_lock lock    <file-or-folder> [--N 15] [--e 3] [--entry main.py] [-o out.vault.json]
  python -m rsa_lock inspect <vault>
  python -m rsa_lock unlock  <vault> --factors <program1_output.json> [--extract DIR] [--no-run] [-- args...]
  python -m rsa_lock unlock  <vault> --p 3 --q 5      (manual, for testing only)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import factors as factors_mod
from .vault import SECRET_LEN, Vault, VaultLockedError, lock, unlock


def _cmd_lock(a: argparse.Namespace) -> int:
    src = Path(a.source)
    out = Path(a.output) if a.output else Path("vaults") / f"{src.resolve().name}.vault.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    vault, _ = lock(src, N=a.N, e=a.e, entry=a.entry)
    vault.save(out)
    print(f"Locked '{vault.name}' (entry: {vault.entry}) behind public key (N={vault.N}, e={vault.e})")
    print(f"Secret: {SECRET_LEN} random values mod N, RSA-encrypted -> {vault.ciphertexts}")
    print(f"Vault written to {out}")
    return 0


def _cmd_inspect(a: argparse.Namespace) -> int:
    v = Vault.load(a.vault)
    print(f"Vault:        {a.vault}")
    print(f"Contains:     {v.name}  (entry: {v.entry})")
    print(f"Created:      {v.created}")
    print(f"Public key:   N = {v.N}, e = {v.e}")
    print(f"Ciphertexts:  {v.ciphertexts}")
    print(f"Payload size: {len(v.payload) * 3 // 4} bytes (encrypted)")
    print("To open it you need d, so you need phi(N), so you need the factors of N.")
    return 0


def _cmd_unlock(a: argparse.Namespace) -> int:
    v = Vault.load(a.vault)
    if a.factors:
        f = factors_mod.load(a.factors, expected_N=v.N)
    elif a.p is not None and a.q is not None:
        f = factors_mod.from_values(v.N, a.p, a.q)
    else:
        print("error: give --factors FILE (Program #1 output) or --p and --q", file=sys.stderr)
        return 2

    print(f"Public key        N = {v.N}, e = {v.e}")
    print(f"Factors           N = {f.p} x {f.q}   [from {f.source}]")
    payload, t = unlock(v, f.p, f.q)  # raises VaultLockedError on a bad key
    print(f"phi(N)            ({t.p}-1)({t.q}-1) = {t.phi}")
    print(f"Private key       d = {t.d}   (check: e*d mod phi = {t.e * t.d % t.phi})")
    print(f"Ciphertexts       {t.ciphertexts}")
    print(f"Decrypted secret  {t.recovered}")
    print(f"Key check         OK, vault unlocked: {', '.join(payload.files())}")

    if a.extract:
        dest = payload.extract(a.extract)
        print(f"Extracted to      {dest}")
    if a.no_run:
        return 0
    print(f"--- running {payload.entry} " + "-" * 40)
    code = payload.run(a.args, workdir=a.extract)
    print(f"--- {payload.entry} exited with code {code}")
    return code


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    passthrough: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, passthrough = argv[:i], argv[i + 1:]

    ap = argparse.ArgumentParser(prog="python -m rsa_lock", description="Lock a program behind a toy RSA key.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_lock = sub.add_parser("lock", help="encrypt a file or folder into a vault")
    p_lock.add_argument("source", help="file or folder to hide")
    p_lock.add_argument("--N", type=int, default=15, help="RSA modulus (default 15)")
    p_lock.add_argument("--e", type=int, default=3, help="public exponent (default 3)")
    p_lock.add_argument("--entry", help="file to run after unlocking (default: the file, or main.py)")
    p_lock.add_argument("-o", "--output", help="vault path (default vaults/<name>.vault.json)")
    p_lock.set_defaults(func=_cmd_lock)

    p_ins = sub.add_parser("inspect", help="show what an attacker sees in a vault")
    p_ins.add_argument("vault")
    p_ins.set_defaults(func=_cmd_inspect)

    p_un = sub.add_parser("unlock", help="break the key with factors of N and run the hidden program")
    p_un.add_argument("vault")
    p_un.add_argument("--factors", help="JSON file written by Program #1 (see rsa_lock/factors.py)")
    p_un.add_argument("--p", type=int, help="manual factor (testing only)")
    p_un.add_argument("--q", type=int, help="manual factor (testing only)")
    p_un.add_argument("--extract", metavar="DIR", help="keep the unlocked files in DIR")
    p_un.add_argument("--no-run", action="store_true", help="unlock (and extract) but don't run")
    p_un.set_defaults(func=_cmd_unlock)

    a = ap.parse_args(argv)
    a.args = passthrough
    try:
        return a.func(a)
    except VaultLockedError as exc:
        print(f"LOCKED: {exc}", file=sys.stderr)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
