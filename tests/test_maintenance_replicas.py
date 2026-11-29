# SPDX-License-Identifier: MIT
"""Every replica follows a switch without a restart
(key-service-cutover-maintenance): the state is read fresh on every check,
not cached per process.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from read_gate_world import KEY_OF, make_world
from wordsworth import maintenance

BODY = {"recipient": "x", "allowed_types": ["PERSON"]}


@pytest.fixture(scope="module")
def world(database_url):
    return make_world(database_url)


def test_two_replicas_follow_the_same_switch(world):
    replica_a = TestClient(world.app(), raise_server_exceptions=False)
    replica_b = TestClient(world.app(), raise_server_exceptions=False)
    headers = {"X-API-Key": KEY_OF["derde"]}

    with world.session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()
    try:
        for client in (replica_a, replica_b):
            resp = client.post("/grants", json=BODY, headers=headers)
            assert resp.status_code == 503
    finally:
        with world.session_factory() as s:
            maintenance.switch_off(s, actor="test")
            s.commit()

    for client in (replica_a, replica_b):
        resp = client.post("/grants", json=BODY, headers=headers)
        assert resp.status_code != 503
