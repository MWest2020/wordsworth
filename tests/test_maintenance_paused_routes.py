# SPDX-License-Identifier: MIT
"""The maintenance gate on the 14 routes `key-service-cutover-maintenance-gate`
did not reach: the two deletions, the role and group-role writes, the grant
writes and the four console role writes
(key-service-cutover-maintenance-gate-routes, task 1).

DB-backed: needs a real Postgres (session_factory fixture)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import inventory_app
from route_rows import ROWS
from wordsworth import maintenance

RETRY_AFTER = "60"
MAINTENANCE_DETAIL = "maintenance: writes are paused, retry later"

#: The rows a paused write could change, by table name (tasks.md §1).
TABLES = ("documents", "audit_records", "pii_mappings", "document_pseudonyms",
         "document_keys", "grants", "roles", "group_roles")

#: The key each paused route is requested with: the upload routes keep the
#: reader/issuer `key-service-cutover-maintenance-gate` already proved;
#: `kderde`, on no list at all, for every route this change adds -- the gate
#: refuses it before its own 403 ever runs (task 1, "Order").
_KEY_OF_PATH = {"/ingest": "klezer", "/reprocess": "klezer",
               "/datasets/pseudonymize": "kuitgever"}

#: Every paused row of `route_rows.py`, derived rather than retyped, with its
#: placeholders filled in by `inventory_app.VALID_ID`.
PAUSED_ROUTES = [
    (r.method, inventory_app._PLACEHOLDER.sub(inventory_app.VALID_ID, r.path),
     _KEY_OF_PATH.get(r.path, "kderde"))
    for r in ROWS if r.paused
]


def _counts(session_factory) -> dict:
    with session_factory() as s:
        return {t: s.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
               for t in TABLES}


def _switch_on(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


@pytest.mark.parametrize("method,path,key", PAUSED_ROUTES)
def test_a_paused_route_answers_503_and_writes_nothing(
        session_factory, method, path, key):
    _switch_on(session_factory)
    client = TestClient(inventory_app.full_app(session_factory=session_factory))
    before = _counts(session_factory)

    resp = client.request(method, path, headers={"X-API-Key": key})

    assert resp.status_code == 503
    assert resp.headers["retry-after"] == RETRY_AFTER
    assert MAINTENANCE_DETAIL in resp.json()["detail"]
    assert _counts(session_factory) == before


@pytest.mark.parametrize("method,path", [
    ("POST", "/grants"),
    ("DELETE", f"/documents/{inventory_app.VALID_ID}"),
])
def test_a_caller_on_no_list_gets_503_not_403_while_paused(
        session_factory, method, path):
    """Order (design.md): on these 14 routes the caller's right is checked in
    the body, so the 503 comes first and `kderde` -- on no list, no right at
    all -- learns only that writes are paused, never that it also lacked the
    right to do this one."""
    _switch_on(session_factory)
    client = TestClient(inventory_app.full_app(session_factory=session_factory))

    resp = client.request(method, path, headers={"X-API-Key": "kderde"})

    assert resp.status_code == 503
