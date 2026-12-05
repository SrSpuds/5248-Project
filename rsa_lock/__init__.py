"""Toy-RSA vault: lock a program behind (N, e) and unlock it with factors from Shor's algorithm."""

from . import factors, rsa_toy
from .vault import (
    AttackTrace,
    UnlockedPayload,
    Vault,
    VaultLockedError,
    lock,
    recover_secret,
    unlock,
    unlock_with_secret,
)


def open_vault(vault_path, factors_path=None, *, p=None, q=None):
    """One-call helper for scripts that use the unlocked payload:

        from rsa_lock import open_vault
        payload, trace = open_vault("vaults/hello.vault.json", "results/factors.json")
        mod = payload.import_module()   # or payload.run()
    """
    v = Vault.load(vault_path)
    f = factors.load(factors_path, expected_N=v.N) if factors_path else factors.from_values(v.N, p, q)
    return unlock(v, f.p, f.q)


__all__ = [
    "AttackTrace", "UnlockedPayload", "Vault", "VaultLockedError",
    "factors", "lock", "open_vault", "recover_secret", "rsa_toy", "unlock", "unlock_with_secret",
]
