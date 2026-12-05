"""
The vault: hide a file, script or whole folder behind a toy RSA public key.

How the lock works:

  1. Pick a random secret: SECRET_LEN numbers s_1..s_k, each in [0, N).
  2. RSA-encrypt each one with the public key:  c_i = s_i^e mod N
     (rsa_toy.rsa_encrypt). Only the c_i are stored in the vault.
  3. Hash the secret into a 256-bit key and use it to encrypt the payload
     (SHAKE-256 keystream and HMAC-SHA256 tamper check).

To unlock, you need the s_i back, which takes d, which takes phi(N), which
takes p and q, which is what Shor's algorithm provides. If the factors (or
the computed d) are wrong, the decrypted s_i are wrong, the key is wrong, and the
HMAC check rejects it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

from . import rsa_toy

FORMAT = "rsa-toy-vault"
VERSION = 1
SECRET_LEN = 16          # number of values mod N in the secret
SKIP_DIRS = {"__pycache__", ".git", ".ipynb_checkpoints", ".venv", "venv"}


class VaultLockedError(Exception):
    """Raised when the recovered key does not open the vault (wrong p, q or d)."""


# Vault file format

@dataclass
class Vault:
    N: int
    e: int
    ciphertexts: list[int]          # c_i = s_i^e mod N, the RSA-encrypted secret
    entry: str                      # file to run/import after unlocking
    name: str                       # original file/folder name
    salt: str                       # base64
    nonce: str                      # base64
    payload: str                    # base64 of encrypted zip
    mac: str = ""                   # base64 HMAC over everything above
    created: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    format: str = FORMAT
    version: int = VERSION

    # serialization
    def _header_bytes(self) -> bytes:
        """Every field except the MAC, in canonical form, so tampering is detected."""
        d = asdict(self)
        d.pop("mac")
        return json.dumps(d, sort_keys=True, separators=(",", ":")).encode()

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "Vault":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != FORMAT:
            raise ValueError(f"{path} is not an {FORMAT} file")
        if data.get("version") != VERSION:
            raise ValueError(f"{path} is vault version {data.get('version')}; this code reads {VERSION}")
        return cls(**data)

    @property
    def public_key(self) -> tuple[int, int]:
        return self.N, self.e


# Symmetric layer

def _derive_keys(secret: list[int], N: int, e: int, salt: bytes) -> tuple[bytes, bytes]:
    material = json.dumps({"N": N, "e": e, "s": secret}, separators=(",", ":")).encode()
    master = hashlib.pbkdf2_hmac("sha256", material, salt, 100_000)
    enc_key = hmac.new(master, b"encrypt", hashlib.sha256).digest()
    mac_key = hmac.new(master, b"authenticate", hashlib.sha256).digest()
    return enc_key, mac_key


def _xor_stream(key: bytes, nonce: bytes, data: bytes) -> bytes:
    stream = hashlib.shake_256(key + nonce).digest(len(data))
    return bytes(a ^ b for a, b in zip(data, stream))


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s.encode())


# Packing the payload

def _pack(source: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if source.is_file():
            z.write(source, source.name)
        else:
            for root, dirs, files in os.walk(source):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for f in files:
                    full = Path(root) / f
                    z.write(full, full.relative_to(source).as_posix())
    return buf.getvalue()


def _default_entry(source: Path) -> str:
    if source.is_file():
        return source.name
    for candidate in ("main.py", "__main__.py", "run.py"):
        if (source / candidate).is_file():
            return candidate
    raise ValueError(f"{source} has no main.py / __main__.py / run.py; pass entry= (--entry) to choose one")


def check_public_key(N: int, e: int) -> None:
    """Sanity-check (N, e) before locking: encryption must be a bijection on Z_N,
    otherwise some secrets could never be recovered. Uses Python's built-in pow
    so the check is independent of the rsa_toy code it is guarding."""
    if N < 6 or e < 2:
        raise ValueError("need N >= 6 and e >= 2")
    if N > 2_000_000:
        return  # too big to check exhaustively; trust the caller
    images = {pow(m, e, N) for m in range(N)}
    if len(images) != N:
        raise ValueError(
            f"e = {e} does not give a valid RSA key for N = {N} "
            f"(encryption is not one-to-one: gcd(e, phi(N)) != 1, or N is not squarefree)"
        )


# Lock / unlock

def lock(source: str | Path, N: int = 15, e: int = 3, entry: str | None = None) -> tuple[Vault, list[int]]:
    """Encrypt `source` (a file or folder) under the public key (N, e).

    Returns (vault, secret). The secret is returned only for demos and tests;
    it is not stored anywhere.
    """
    source = Path(source).resolve()
    if not source.exists():
        raise FileNotFoundError(source)
    check_public_key(N, e)

    entry = entry or _default_entry(source)
    zipped = _pack(source)
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        if entry not in z.namelist():
            raise ValueError(f"entry '{entry}' is not in the payload (have: {', '.join(z.namelist())})")

    secret = [secrets.randbelow(N) for _ in range(SECRET_LEN)]
    ciphertexts = [int(rsa_toy.rsa_encrypt(s, e, N)) for s in secret]

    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(secret, N, e, salt)

    vault = Vault(
        N=N, e=e, ciphertexts=ciphertexts, entry=entry, name=source.name,
        salt=_b64(salt), nonce=_b64(nonce),
        payload=_b64(_xor_stream(enc_key, nonce, zipped)),
    )
    vault.mac = _b64(hmac.new(mac_key, vault._header_bytes(), hashlib.sha256).digest())
    return vault, secret


@dataclass
class AttackTrace:
    """Every intermediate value of the attack, for printing in the demo."""
    N: int
    e: int
    p: int
    q: int
    phi: int
    d: int
    ciphertexts: list[int]
    recovered: list[int]


def recover_secret(vault: Vault, p: int, q: int) -> AttackTrace:
    """Part 6 steps 3-5 on the vault's secret, using the rsa_toy functions."""
    if p * q != vault.N:
        raise ValueError(f"{p} x {q} != N = {vault.N}")
    phi = int(rsa_toy.compute_phi(p, q))
    d = int(rsa_toy.private_exponent(vault.e, phi))
    recovered = [int(rsa_toy.rsa_decrypt(c, d, vault.N)) for c in vault.ciphertexts]
    return AttackTrace(vault.N, vault.e, p, q, phi, d, list(vault.ciphertexts), recovered)


def unlock_with_secret(vault: Vault, secret: list[int]) -> "UnlockedPayload":
    """Decrypt the payload given the recovered secret values."""
    salt, nonce = _unb64(vault.salt), _unb64(vault.nonce)
    enc_key, mac_key = _derive_keys(list(secret), vault.N, vault.e, salt)
    expected = hmac.new(mac_key, vault._header_bytes(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _unb64(vault.mac)):
        raise VaultLockedError(
            "key check failed: the recovered secret is wrong (check p, q, phi and d), "
            "or the vault file was modified"
        )
    zipped = _xor_stream(enc_key, nonce, _unb64(vault.payload))
    return UnlockedPayload(zipped=zipped, entry=vault.entry, name=vault.name)


def unlock(vault: Vault, p: int, q: int) -> tuple["UnlockedPayload", AttackTrace]:
    """Break the toy key with the factors p, q and open the vault."""
    trace = recover_secret(vault, p, q)
    return unlock_with_secret(vault, trace.recovered), trace


# Using the unlocked payload

@dataclass
class UnlockedPayload:
    zipped: bytes
    entry: str
    name: str

    def files(self) -> list[str]:
        with zipfile.ZipFile(io.BytesIO(self.zipped)) as z:
            return z.namelist()

    def read(self, member: str | None = None) -> bytes:
        """Raw bytes of one file (default: the entry file) without writing to disk."""
        with zipfile.ZipFile(io.BytesIO(self.zipped)) as z:
            return z.read(member or self.entry)

    def extract(self, dest: str | Path) -> Path:
        """Write the payload into `dest` (created if needed) and return it."""
        dest = Path(dest).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(self.zipped)) as z:
            for member in z.namelist():
                target = (dest / member).resolve()
                if dest != target and dest not in target.parents:
                    raise ValueError(f"unsafe path in payload: {member}")
            z.extractall(dest)
        return dest

    def run(self, args: list[str] | None = None, workdir: str | Path | None = None) -> int:
        """Run the entry file. Python files run with this interpreter; anything
        else is executed directly. Uses a temporary folder (deleted afterwards)
        unless `workdir` is given. Returns the exit code."""
        tmp = None
        if workdir is None:
            tmp = tempfile.mkdtemp(prefix="rsa_unlocked_")
            workdir = tmp
        try:
            root = self.extract(workdir)
            target = root / self.entry
            cmd = [sys.executable, str(target)] if target.suffix == ".py" else [str(target)]
            sys.stdout.flush()
            return subprocess.run(cmd + list(args or []), cwd=root).returncode
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)

    def import_module(self, workdir: str | Path | None = None) -> ModuleType:
        """Import the entry .py file as a module and return it, so you can call
        its functions from other code. Its folder is added to sys.path so
        the payload's own imports work. Files stay on disk in `workdir` (a temp
        folder by default) while the module is in use."""
        if not self.entry.endswith(".py"):
            raise ValueError(f"entry '{self.entry}' is not a Python file")
        root = self.extract(workdir or tempfile.mkdtemp(prefix="rsa_unlocked_"))
        target = root / self.entry
        if str(target.parent) not in sys.path:
            sys.path.insert(0, str(target.parent))
        mod_name = f"unlocked_{Path(self.entry).stem}"
        spec = importlib.util.spec_from_file_location(mod_name, target)
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
        return module
