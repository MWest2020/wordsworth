# SPDX-License-Identifier: MIT
"""The `paused` half of the inventory walk (key-service-cutover-maintenance-gate):
every route the maintenance gate refuses is declared `paused=True` in
`route_rows.py`, and nothing else is.

`paused_mismatch` lives here, not in `route_inventory.py` (207 lines) or
`test_route_inventory.py` (201 lines), both already over AGENTS.md's 200-line
cap and not to grow (design.md "The inventory")."""
from __future__ import annotations

from fastapi import Depends
from fastapi.routing import APIRoute

from inventory_app import _rebuilt_ingest_app, full_app
from route_rows import ROWS
from route_inventory import collect_routes
from wordsworth import read_gate

PAUSED = {("POST", "/ingest"), ("POST", "/reprocess"),
         ("POST", "/datasets/pseudonymize"),
         ("DELETE", "/documents/{document_id}"),
         ("DELETE", "/dossiers/{dossier_id}"),
         ("POST", "/roles"), ("PUT", "/roles/{name}/types"),
         ("POST", "/roles/{name}/deactivate"),
         ("POST", "/roles/{name}/activate"),
         ("PUT", "/group-roles/{group}/{role}"),
         ("DELETE", "/group-roles/{group}/{role}"),
         ("POST", "/grants"), ("POST", "/grants/{grant_id}/revoke"),
         ("POST", "/console/roles"), ("POST", "/console/roles/switch"),
         ("POST", "/console/group-roles"),
         ("POST", "/console/group-roles/delete"),
         ("POST", "/console/share"),
         ("POST", "/console/shares/{share_id}/revoke")}


def paused_mismatch(routes: dict, rows=ROWS) -> set:
    """Rows whose `paused` differs from whether their route declares the
    maintenance gate, in either direction."""
    return {(r.method, r.path) for r in rows
            if (r.method, r.path) in routes
            and r.paused != read_gate.declares_maintenance(
                routes[(r.method, r.path)].route)}


def test_the_walk_on_the_real_application():
    assert paused_mismatch(collect_routes(full_app())) == set()


def test_exactly_nineteen_rows_are_paused():
    assert {(r.method, r.path) for r in ROWS if r.paused} == PAUSED


def test_a_route_missing_the_gate_is_caught():
    old = next(r for r in full_app().router.routes
               if isinstance(r, APIRoute) and r.path == "/ingest")
    corpus_only = [d for d in old.dependencies
                  if getattr(d.dependency, "name", None) == "corpus-read"]
    app = _rebuilt_ingest_app(dependencies=corpus_only)
    assert paused_mismatch(collect_routes(app)) == {("POST", "/ingest")}


def test_a_route_with_a_surplus_gate_is_caught():
    app = full_app()
    ingest = next(r for r in app.router.routes
                 if isinstance(r, APIRoute) and r.path == "/ingest")
    maintenance_gate = next(d.call for d in ingest.dependant.dependencies
                            if isinstance(d.call, read_gate.MaintenanceGate))
    i, feedback = next(
        (i, r) for i, r in enumerate(app.router.routes)
        if isinstance(r, APIRoute)
        and r.path == "/documents/{document_id}/feedback")
    app.router.routes[i] = APIRoute(
        feedback.path, feedback.endpoint, methods=feedback.methods,
        dependencies=[*feedback.dependencies, Depends(maintenance_gate)])
    assert paused_mismatch(collect_routes(app)) == {
        ("POST", "/documents/{document_id}/feedback")}
