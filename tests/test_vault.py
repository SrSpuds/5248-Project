"""End-to-end vault tests: lock, unlock, tamper detection, factors files and the cli.

Run:  python -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rsa_lock import Vault, VaultLockedError, factors, lock, rsa_toy, unlock
from rsa_lock.__main__ import main as cli

ROOT = Path(__file__).resolve().parent.parent
HELLO = ROOT / "payloads" / "hello"


class TestVault(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_round_trip_N15(self):
        vault, secret = lock(HELLO, N=15, e=3)
        payload, trace = unlock(vault, 3, 5)
        self.assertEqual(trace.d, 3)
        self.assertEqual(trace.recovered, secret)
        self.assertEqual(sorted(payload.files()), ["main.py", "secret_message.py"])

    def test_round_trip_N21(self):
        vault, secret = lock(HELLO, N=21, e=5)
        payload, trace = unlock(vault, 7, 3)
        self.assertEqual((trace.phi, trace.d), (12, 5))
        self.assertEqual(trace.recovered, secret)

    def test_save_load_and_import(self):
        vault, _ = lock(HELLO)
        path = vault.save(self.tmp / "v.vault.json")
        payload, _ = unlock(Vault.load(path), 3, 5)
        mod = payload.import_module(self.tmp / "out")
        self.assertIn("Hello, Noah!", mod.greet("Noah"))

    def test_wrong_d_stays_locked(self):
        from rsa_lock.vault import unlock_with_secret
        vault, secret = lock(HELLO)
        wrong = [rsa_toy.rsa_decrypt(c, 5, 15) for c in vault.ciphertexts]  # d=5 instead of 3
        if wrong != secret:
            with self.assertRaises(VaultLockedError):
                unlock_with_secret(vault, wrong)

    def test_tampering_detected(self):
        vault, _ = lock(HELLO)
        vault.entry = "secret_message.py"
        with self.assertRaises(VaultLockedError):
            unlock(vault, 3, 5)

    def test_bad_public_key_rejected(self):
        with self.assertRaises(ValueError):
            lock(HELLO, N=15, e=2)  # gcd(2, 8) != 1

    def test_factors_file_formats(self):
        for data in (
            {"N": 15, "p": 5, "q": 3},
            {"N": 15, "factors": [3, 5]},
            {"N": 15, "attempts": [{"y": 0, "factors": None}, {"y": 64, "factors": [3, 5]}]},
        ):
            f = self.tmp / "f.json"
            f.write_text(json.dumps(data))
            self.assertEqual((factors.load(f).p, factors.load(f).q), (3, 5))
        f.write_text(json.dumps({"N": 15, "factors": [1, 15]}))
        with self.assertRaises(ValueError):
            factors.load(f)

    def test_cli_lock_unlock_run(self):
        vpath = self.tmp / "hello.vault.json"
        fpath = self.tmp / "factors.json"
        fpath.write_text(json.dumps({"N": 15, "factors": [3, 5]}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli(["lock", str(HELLO), "-o", str(vpath)]), 0)
            self.assertEqual(cli(["unlock", str(vpath), "--factors", str(fpath), "--no-run"]), 0)
        self.assertIn("d = 3", out.getvalue())


if __name__ == "__main__":
    unittest.main()
