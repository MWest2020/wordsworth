"""Fixtures for the key service's own tests. Chained off the repo-wide
``tests/conftest.py`` (``database_url``, ``session_factory``,
``keyservice_database_url``, ``keyservice_session_factory``): pytest loads
conftest files up the directory tree, so those fixtures (Docker-backed
PostgreSQL, skip-if-unavailable, the service's own private database) are
available here unchanged.
"""
from __future__ import annotations

import sys

import pytest


class _PoisonedSettings:
    """Every attribute access raises -- design.md "Reuse and imports" rule 2:
    no service code path may read ``wordsworth.config.settings``."""

    def __getattr__(self, name):
        raise AssertionError(
            f"a key-service code path read wordsworth.config.settings.{name}")


@pytest.fixture(autouse=True)
def no_wordsworth_config(request, monkeypatch):
    """Replaces ``settings`` in ``wordsworth.config`` and in every already
    loaded ``wordsworth.*`` module that bound it by name (``from .config
    import settings``) with an object that raises on any attribute access.
    Scoped to this directory only (an autouse fixture in a subdirectory
    conftest applies to that subdirectory's tests, not wordsworth's own,
    which legitimately read ``config.settings`` everywhere).

    Skipped for a test that itself requests wordsworth's own
    ``session_factory`` fixture: that fixture builds a REAL wordsworth
    database (for a drift or isolation comparison) via
    ``wordsworth.db.make_engine``, which legitimately reads
    ``config.settings`` -- that is wordsworth's test infrastructure, not a
    key-service code path, and is not what rule 2 guards against."""
    if "session_factory" in request.fixturenames:
        yield
        return
    poison = _PoisonedSettings()
    monkeypatch.setattr("wordsworth.config.settings", poison)
    for name, module in list(sys.modules.items()):
        if not name.startswith("wordsworth") or name.startswith("wordsworth.keyservice"):
            continue
        if hasattr(module, "settings"):
            monkeypatch.setattr(module, "settings", poison)
    yield
