# SPDX-License-Identifier: MIT
"""The maintenance gate, and its effect on the three routes it pauses
(key-service-cutover-maintenance-gate).

DB-backed where maintenance is actually switched on: a real Postgres,
switched through `maintenance.switch_on`/`switch_off` directly on a session
from the same factory the app uses -- the HTTP surface to do that over the
wire is a later change (key-service-cutover-switch). Skips without Postgres.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import inventory_app
from wordsworth import maintenance, read_gate, read_gate_maintenance

SRC = Path(__file__).parent.parent / "src" / "wordsworth"

RETRY_AFTER = "60"
MAINTENANCE_DETAIL = "maintenance: writes are paused, retry later"

#: The rows a paused write could change, by table name (tasks.md §2).
TABLES = ("documents", "audit_records", "pii_mappings", "document_pseudonyms",
         "document_keys", "grants", "roles", "group_roles")

#: The three paused routes, each with a caller who holds the right-hand gate.
UPLOAD_ROUTES = [
    ("POST", "/ingest", "klezer"),
    ("POST", "/reprocess", "klezer"),
    ("POST", "/datasets/pseudonymize", "kuitgever"),
]


# --- The gate module itself (task 1) ----------------------------------------

def test_maintenance_gate_is_the_same_class_from_either_module():
    assert read_gate.MaintenanceGate is read_gate_maintenance.MaintenanceGate
    assert (read_gate.declares_maintenance
           is read_gate_maintenance.declares_maintenance)


def test_read_gate_maintenance_imports_first_in_a_fresh_interpreter():
    subprocess.run(
        [sys.executable, "-c", "import wordsworth.read_gate_maintenance"],
        check=True)


@pytest.mark.parametrize("name", ["read_gate.py", "read_gate_maintenance.py"])
def test_the_module_stays_under_two_hundred_lines(name):
    assert len((SRC / name).read_text().splitlines()) <= 200


# --- The gate on the three routes --------------------------------------------

def _counts(session_factory) -> dict:
    with session_factory() as s:
        return {t: s.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
               for t in TABLES}


def _app(session_factory):
    return inventory_app.full_app(session_factory=session_factory)


def _switch_on(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


@pytest.mark.parametrize("method,path,key", UPLOAD_ROUTES)
def test_a_paused_write_answers_503_and_changes_nothing(
        session_factory, method, path, key):
    _switch_on(session_factory)
    client = TestClient(_app(session_factory))
    before = _counts(session_factory)

    resp = client.request(method, path, headers={"X-API-Key": key})

    assert resp.status_code == 503
    assert resp.headers["retry-after"] == RETRY_AFTER
    assert MAINTENANCE_DETAIL in resp.json()["detail"]
    assert _counts(session_factory) == before


@pytest.mark.parametrize("method,path", [(m, p) for m, p, _ in UPLOAD_ROUTES])
def test_a_caller_on_no_list_gets_403_not_503_while_paused(
        session_factory, method, path):
    """Order (design.md): the caller-right gate runs before the maintenance
    gate, so a caller it would refuse anyway still gets its own 403."""
    _switch_on(session_factory)
    client = TestClient(_app(session_factory))

    resp = client.request(method, path, headers={"X-API-Key": "kderde"})

    assert resp.status_code == 403


def test_reprocess_with_maintenance_off_answers_200(session_factory):
    """The gate lets the request through when maintenance is off, and takes
    no query parameter of its own: an empty database has nothing to
    reprocess."""
    client = TestClient(_app(session_factory))

    resp = client.post("/reprocess", json={}, headers={"X-API-Key": "klezer"})

    assert resp.status_code == 200, resp.text


def test_maintenance_on_raised_inside_a_route_body_gets_the_same_503():
    """The app-level handler: nothing in this change raises `MaintenanceOn`
    inside a route body (the writers change does), so this proves the
    handler with a scratch route."""
    app = inventory_app.full_app()

    @app.get("/scratch-maintenance-on")
    def scratch():
        raise maintenance.MaintenanceOn()

    client = TestClient(app)
    resp = client.get("/scratch-maintenance-on", headers={"X-API-Key": "klezer"})

    assert resp.status_code == 503
    assert resp.headers["retry-after"] == RETRY_AFTER
    assert MAINTENANCE_DETAIL in resp.json()["detail"]
