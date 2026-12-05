"""Connect to IBM Quantum with the account saved by QiskitRuntimeService.save_account()."""

from __future__ import annotations

try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pip install truststore
    pass

from qiskit_ibm_runtime import QiskitRuntimeService


def get_service() -> QiskitRuntimeService:
    return QiskitRuntimeService()


def get_backend(name: str | None = None):
    """A named backend, or the least busy real device if name is None."""
    service = get_service()
    if name:
        return service.backend(name)
    return service.least_busy(simulator=False, operational=True)
