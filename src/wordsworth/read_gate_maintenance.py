# SPDX-License-Identifier: MIT
"""The maintenance gate: a declarable FastAPI dependency like the
caller-right gates in ``read_gate``, but checking the key-lifecycle stream
(`maintenance.is_on`) instead of a caller label
(key-service-cutover-maintenance-gate).

Lives in its own module, not ``read_gate.py``, to keep that file under
AGENTS.md's 200-line cap without trimming unrelated prose. ``read_gate``
re-exports both names below through a module-level ``__getattr__``, so
``read_gate.MaintenanceGate`` and ``read_gate.declares_maintenance`` hold for
every caller -- see design.md "The import cycle".
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from . import maintenance
from .read_gate import Gate


class MaintenanceGate(Gate):
    """Refuses a write with 503 while maintenance mode is on.

    The ``allowed`` callable passed to ``Gate.__init__`` is never consulted:
    this class overrides ``__call__`` entirely, so it is only there to keep
    ``Gate``'s constructor contract. The state is read fresh on every call
    (``maintenance.is_on`` caches nothing), so every replica follows without
    a restart.
    """

    def __init__(self, session_factory) -> None:
        super().__init__("maintenance",
                         "maintenance: writes are paused, retry later",
                         lambda caller: True)
        self._session_factory = session_factory

    def __call__(self, request: Request) -> None:
        # Typed as `Request` so FastAPI resolves it as the current request,
        # not as a required query parameter (which an untyped `request` would
        # become, answering 422 instead of running the check).
        with self._session_factory() as session:
            try:
                maintenance.refuse_if_on(session)
            except maintenance.MaintenanceOn:
                raise HTTPException(status_code=503, detail=self._detail,
                                    headers={"Retry-After": "60"})


def declares_maintenance(route) -> bool:
    """Whether ``route`` declares :class:`MaintenanceGate` among its
    dependencies -- read off ``route.dependant``, like ``gate_of`` reads a
    caller-right gate, so a test can ask without sending a request."""
    dependant = getattr(route, "dependant", None)
    if dependant is None:
        return False
    return any(isinstance(getattr(d, "call", None), MaintenanceGate)
              for d in dependant.dependencies)
