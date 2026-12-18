# SPDX-License-Identifier: MIT
"""design.md "Configuration": driver selection by
``WORDSWORTH_KEY_OPERATIONS``, the startup refusal, and ``build_factory``'s
own refusals for a missing URL or token."""
from __future__ import annotations

import pytest

from wordsworth.key_operations_config import KeyOperationsConfigError, build_factory, check_startup
from wordsworth.key_operations_inprocess import InProcessKeyOperations


def test_unset_passes_startup(monkeypatch):
    monkeypatch.delenv("WORDSWORTH_KEY_OPERATIONS", raising=False)
    check_startup()


def test_inprocess_passes_startup(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_KEY_OPERATIONS", "inprocess")
    check_startup()


def test_service_refuses_and_names_the_switch(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_KEY_OPERATIONS", "service")
    with pytest.raises(KeyOperationsConfigError, match="key-service-cutover-operations"):
        check_startup()


def test_unknown_value_refuses_and_names_it(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_KEY_OPERATIONS", "sideways")
    with pytest.raises(KeyOperationsConfigError, match="sideways"):
        check_startup()


def test_build_factory_service_without_url_names_the_variable(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_KEY_OPERATIONS", "service")
    monkeypatch.delenv("WORDSWORTH_KEY_SERVICE_URL", raising=False)
    monkeypatch.setenv("WORDSWORTH_KEY_SERVICE_TOKEN", "topsecret")
    with pytest.raises(KeyOperationsConfigError, match="WORDSWORTH_KEY_SERVICE_URL") as exc:
        build_factory(objects=object())
    assert "topsecret" not in str(exc.value)


def test_build_factory_service_without_token_names_the_variable(monkeypatch):
    monkeypatch.setenv("WORDSWORTH_KEY_OPERATIONS", "service")
    monkeypatch.setenv("WORDSWORTH_KEY_SERVICE_URL", "http://keyservice:8080")
    monkeypatch.delenv("WORDSWORTH_KEY_SERVICE_TOKEN", raising=False)
    with pytest.raises(KeyOperationsConfigError, match="WORDSWORTH_KEY_SERVICE_TOKEN") as exc:
        build_factory(objects=object())
    assert "WORDSWORTH_KEY_SERVICE_TOKEN is unset" in str(exc.value)


def test_build_factory_inprocess_builds_the_inprocess_driver(monkeypatch):
    monkeypatch.delenv("WORDSWORTH_KEY_OPERATIONS", raising=False)
    sentinel_provider, sentinel_originals = object(), object()
    factory = build_factory(key_provider=sentinel_provider, originals=sentinel_originals)
    ops = factory(session=None)
    assert isinstance(ops, InProcessKeyOperations)
    assert ops._keys is sentinel_provider
    assert ops._originals is sentinel_originals
