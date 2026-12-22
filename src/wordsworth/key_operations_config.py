# SPDX-License-Identifier: MIT
"""Driver selection for `KeyOperations` (design.md "Configuration"): which
driver `WORDSWORTH_KEY_OPERATIONS` names, and the settings the service
driver needs. A new module rather than growing `config.py` (already 469
lines against the 200-line rule). Prefixed `WORDSWORTH_`, because
`KEYSERVICE_*` is the service's own namespace (`keyservice/config.py`)."""
from __future__ import annotations

import os

import httpx

from .key_operations import KeyOperations, KeyOperationsFactory
from .key_operations_inprocess import InProcessKeyOperations
from .key_operations_service import ServiceKeyOperations

#: Named in the refusal message for `service`: the change that wires a
#: caller to the interface and removes the refusal.
_SWITCH_CHANGE = "key-service-cutover-operations"


class KeyOperationsConfigError(Exception):
    """Raised by `check_startup` or `build_factory`. Never carries the
    bearer token."""


def _driver() -> str:
    value = os.environ.get("WORDSWORTH_KEY_OPERATIONS", "").strip()
    if value in ("", "inprocess"):
        return "inprocess"
    if value == "service":
        return "service"
    raise KeyOperationsConfigError(
        f"WORDSWORTH_KEY_OPERATIONS must be 'inprocess' or 'service', got {value!r}")


def check_startup() -> None:
    """Refuses to start before anything else is built. `service` refuses to
    start while no caller is wired to the interface -- true for this whole
    change, because a setting that silently does nothing is a fallback in
    disguise. Any other value refuses to start and names the value (via
    `_driver`)."""
    if _driver() == "service":
        raise KeyOperationsConfigError(
            "WORDSWORTH_KEY_OPERATIONS=service refuses to start until "
            f"{_SWITCH_CHANGE} wires a caller to the KeyOperations interface")


def build_factory(*, key_provider=None, originals=None, objects=None,
                  client: httpx.Client | None = None) -> KeyOperationsFactory:
    """A factory for the driver `WORDSWORTH_KEY_OPERATIONS` names, read when
    this is called. `inprocess` needs `key_provider` and `originals`.
    `service` needs `objects`; without `client` it builds its own
    `httpx.Client` from `WORDSWORTH_KEY_SERVICE_*` (tests pass their own --
    a `fastapi.testclient.TestClient` over the service app is an
    `httpx.Client`)."""
    if _driver() == "inprocess":
        def factory(session) -> KeyOperations:
            return InProcessKeyOperations(session, key_provider, originals)
        return factory

    service_client = client if client is not None else _build_client()

    def factory(session) -> KeyOperations:
        return ServiceKeyOperations(service_client, objects)
    return factory


def _build_client() -> httpx.Client:
    url = os.environ.get("WORDSWORTH_KEY_SERVICE_URL", "")
    if not url:
        raise KeyOperationsConfigError("WORDSWORTH_KEY_SERVICE_URL is unset or empty")
    token = os.environ.get("WORDSWORTH_KEY_SERVICE_TOKEN", "")
    if not token:
        raise KeyOperationsConfigError("WORDSWORTH_KEY_SERVICE_TOKEN is unset or empty")
    timeout = float(os.environ.get("WORDSWORTH_KEY_SERVICE_TIMEOUT", "30"))
    return httpx.Client(base_url=url, headers={"Authorization": f"Bearer {token}"},
                        timeout=timeout)
