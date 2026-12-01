# SPDX-License-Identifier: MIT
"""Reads stay up while maintenance pauses writes
(key-service-cutover-maintenance-gate-routes, task 2): searching, the
console's pages and reveal answer exactly as they do with maintenance off,
and none of them ever answers 503.

DB-backed: needs a real Postgres (database_url fixture). Builds its own
seeded world (`read_gate_world.make_world`), separate from the module-scoped
one `test_read_gate_writes.py` shares, and switches maintenance off again at
the end so it is left as it was found."""
from __future__ import annotations

import pytest

from read_gate_world import KEYS, make_world
from wordsworth import maintenance


@pytest.fixture(scope="module")
def world(database_url):
    return make_world(database_url)


@pytest.fixture(scope="module")
def client(world):
    return world.client(api_keys={**KEYS, "kmark": "mark"})


def _switch_on(world) -> None:
    with world.session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


def _switch_off(world) -> None:
    with world.session_factory() as s:
        maintenance.switch_off(s, actor="test")
        s.commit()


def _requests(world):
    return [
        ("GET", "/search",
         {"params": {"q": "parkeervergunning", "dossier": world.dossier_name}},
         "klezer"),
        ("GET", "/console", {}, "kuitgever"),
        ("GET", "/console/roles", {}, "kuitgever"),
        ("POST", f"/documents/{world.doc_id}/reveal",
         {"json": {"grant_id": world.grant_id}}, "kmark"),
    ]


@pytest.mark.parametrize("index", range(4))
def test_a_read_answers_the_same_with_maintenance_on_or_off(world, client, index):
    method, path, kw, key = _requests(world)[index]
    headers = {"X-API-Key": key}

    _switch_off(world)
    off = client.request(method, path, headers=headers, **kw)
    _switch_on(world)
    on = client.request(method, path, headers=headers, **kw)

    assert on.status_code == off.status_code
    assert on.status_code != 503


def test_maintenance_is_off_again(world):
    """Leaves the shared Postgres as the next module finds it."""
    _switch_off(world)
    with world.session_factory() as s:
        assert not maintenance.is_on(s)
