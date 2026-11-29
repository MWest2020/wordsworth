# SPDX-License-Identifier: MIT
"""`Row.paused` against the real application (key-service-cutover-maintenance).

In a new file, not `route_inventory.py` (207 lines) or `test_route_inventory.py`
(201): both are already over 200 lines (design.md "How the HTTP gate works").
"""
from __future__ import annotations

from inventory_app import full_app, overmaintained_feedback_app, unmaintained_grants_app
from route_inventory import ROWS, collect_routes
from wordsworth import read_gate


def paused_mismatch(routes: dict, rows=ROWS) -> set:
    """Rows whose `paused` differs from whether the route actually declares
    the maintenance gate, in either direction."""
    return {(r.method, r.path) for r in rows
            if (r.method, r.path) in routes
            and r.paused != read_gate.declares_maintenance(
                routes[(r.method, r.path)].route)}


def test_the_walk_on_the_real_application():
    assert paused_mismatch(collect_routes(full_app())) == set()


def test_removing_the_gate_from_a_paused_route_fails():
    assert paused_mismatch(collect_routes(unmaintained_grants_app())) == {
        ("POST", "/grants")}


def test_adding_the_gate_to_an_unpaused_write_fails():
    assert paused_mismatch(collect_routes(overmaintained_feedback_app())) == {
        ("POST", "/documents/{document_id}/feedback")}
