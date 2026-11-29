# SPDX-License-Identifier: MIT
"""The 17 paused routes refuse in maintenance (key-service-cutover-maintenance,
design.md "What pauses"), with nothing written, and reads stay up. DB-backed:
skips without a Postgres.
"""
from __future__ import annotations

import pytest

from read_gate_world import KEY_OF, make_world, send
from wordsworth import maintenance

PDF = {"files": ("a.pdf", b"%PDF-1.4 not really", "application/pdf")}
MAINTENANCE = {"detail": "maintenance: writes are paused, retry later"}

#: (method, path, caller): the caller who would otherwise clear the right
#: checked in the route's body, so the 503 below is maintenance's, not a 403.
#: /reprocess and /datasets/pseudonymize also declare a caller-right gate
#: ahead of maintenance (design.md "Order"), so these two need a caller who
#: passes it to see the 503 rather than that gate's 403; /ingest is tested
#: separately, below, because it is a file upload.
ROUTES = [
    ("POST", "/reprocess", "lezer"),
    ("POST", "/datasets/pseudonymize", "uitgever"),
    ("DELETE", "/documents/{document_id}", "derde"),
    ("DELETE", "/dossiers/{dossier_id}", "derde"),
    ("POST", "/roles", "derde"),
    ("PUT", "/roles/{name}/types", "derde"),
    ("POST", "/roles/{name}/deactivate", "derde"),
    ("POST", "/roles/{name}/activate", "derde"),
    ("PUT", "/group-roles/{group}/{role}", "derde"),
    ("DELETE", "/group-roles/{group}/{role}", "derde"),
    ("POST", "/grants", "derde"),
    ("POST", "/grants/{grant_id}/revoke", "derde"),
    ("POST", "/console/roles", "derde"),
    ("POST", "/console/roles/switch", "derde"),
    ("POST", "/console/group-roles", "derde"),
    ("POST", "/console/group-roles/delete", "derde"),
]


@pytest.fixture(scope="module")
def world(database_url):
    return make_world(database_url)


@pytest.fixture(scope="module")
def client(world):
    return world.client()


@pytest.fixture(scope="module", autouse=True)
def _maintenance_on(world):
    with world.session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()
    yield
    with world.session_factory() as s:
        maintenance.switch_off(s, actor="test")
        s.commit()


@pytest.mark.parametrize("method,path,label", ROUTES,
                         ids=[f"{m} {p}" for m, p, _ in ROUTES])
def test_a_paused_route_refuses_and_writes_nothing(world, client, method, path, label):
    before = world.snapshot()
    resp = send(client, world, method, path, label)
    assert (resp.status_code, resp.headers.get("Retry-After")) == (503, "60")
    assert resp.json() == MAINTENANCE
    assert world.snapshot() == before


def test_ingest_refuses_and_writes_nothing(world, client):
    before = world.snapshot()
    resp = client.post("/ingest", files=PDF, params={"dossier": world.dossier_name},
                       headers={"X-API-Key": KEY_OF["lezer"]})
    assert (resp.status_code, resp.headers.get("Retry-After")) == (503, "60")
    assert resp.json() == MAINTENANCE
    assert world.snapshot() == before


def test_reads_stay_up(world, client):
    reader = {"X-API-Key": KEY_OF["lezer"]}
    admin = {"X-API-Key": KEY_OF["uitgever"]}
    resp = client.get("/search", params={"q": "parkeervergunning",
                                         "dossier": world.dossier_name},
                      headers=reader)
    assert resp.status_code == 200
    assert client.get("/console", headers=reader).status_code not in (401, 403, 503)
    assert client.get("/console/roles", headers=admin).status_code == 200
