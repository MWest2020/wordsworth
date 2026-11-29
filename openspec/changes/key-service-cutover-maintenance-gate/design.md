# Design

The design is the one in `key-service-cutover-maintenance/design.md`,
unchanged (sections "What pauses: 17 routes", "How the HTTP gate works" and
the HTTP part of "The refusal"). It is repeated here for the part this change
builds, and it builds on `maintenance.py` from that change.

## The gate

`MaintenanceGate` and `declares_maintenance` live in a new module,
`read_gate_maintenance.py`, and are re-exported from `read_gate`, so the public
names `read_gate.MaintenanceGate` and `read_gate.declares_maintenance` do not
change. This keeps `read_gate.py` (161 lines today) under 200 lines without
trimming unrelated prose. The precondition is hard: `maintenance.py` must
already be on `main` from `key-service-cutover-maintenance` (#576); this change
does not write it.

- `read_gate.MaintenanceGate(session_factory)` is a `Gate` subclass named
  `maintenance`. Its call opens a short session and calls
  `maintenance.refuse_if_on`, turning `MaintenanceOn` into status `503`, header
  `Retry-After: 60`, body `{"detail": "maintenance: writes are paused, retry
  later"}`. The same answer holds for API and console routes. The `wordsworth`
  client already retries 503 with `Retry-After`.
- `read_gate.build(...)` gains a `session_factory` keyword and `Gates` gains a
  `maintenance: Gate | None` field, `None` without a session factory.
- The state is read on every check, with no cache, so every replica follows
  without a restart. Only paused writes pay for the query; reads do not check.
- An app-level exception handler maps a `MaintenanceOn` raised inside a route
  to the same 503.

## What pauses: 17 routes

`POST /ingest`, `POST /reprocess`, `POST /datasets/pseudonymize`,
`DELETE /documents/{document_id}`, `DELETE /dossiers/{dossier_id}`,
`POST /roles`, `PUT /roles/{name}/types`, `POST /roles/{name}/deactivate`,
`POST /roles/{name}/activate`, `PUT /group-roles/{group}/{role}`,
`DELETE /group-roles/{group}/{role}`, `POST /grants`,
`POST /grants/{grant_id}/revoke`, `POST /console/roles`,
`POST /console/roles/switch`, `POST /console/group-roles`,
`POST /console/group-roles/delete`.

**Not paused, on purpose:** every GET, reveal and `reveal.pdf`, feedback,
topics, topic labels, summaries, the console's topic and combination writes,
and console login. Deletion is paused (odin), so the migration's verification
needs no tolerance for a deletion mid-copy.

## Registration

In FastAPI 0.139 only `add_api_route` takes `route_class_override`, not the
decorators. So each of the 16 paused routes now registered with a decorator is
rewritten as one `add_api_route` call with the same keyword arguments,
`dependencies=[…existing…, Depends(gates.maintenance)]` and
`route_class_override=read_gate.GateFirst`, as `/ingest` already is (which
only gains the dependency). The console routes use `router.add_api_route`.
`console.build_router` and `console_roles.mount` gain a `maintenance`
parameter that passes the gate to the four console role writes. There stays
one registration per route, so `count_registrations` and
`registration_mismatch` still match.

## Order

The maintenance gate is declared **last**. `GateFirst` runs the declared gates
in order before FastAPI reads a form or JSON body, so a refused upload is never
spooled. On a route with a caller-right gate (`/ingest` and `/reprocess`:
`corpus-read`; `/datasets/pseudonymize`: `grant-admin`) that gate's 403 comes
first. On a route whose right is checked in its body (the two DELETE routes,
the grant, role and group-role routes, the four console role writes) the 503
comes first and tells an unauthorised caller only that writes are paused.

## The inventory

`read_gate.gate_of` skips the maintenance gate, so the existing checks keep
seeing the caller-right gate. `read_gate.declares_maintenance(route) -> bool`
reports it. `tests/route_rows.py`: `Row` gains `paused: bool = False`, true on
exactly the 17 rows. `paused_mismatch(routes)` returns the rows whose `paused`
differs from `declares_maintenance(route)`, in either direction. As
`tests/route_inventory.py` (207 lines) and `tests/test_route_inventory.py`
(201) are over 200 lines, the helper and its tests go in a new
`tests/test_route_inventory_paused.py`. Two reach tests show the check bites:
a scratch app with the gate removed from one paused route, and one with it
added to an unpaused write, each give a non-empty mismatch (the pattern of
`ungated_search_app` in `tests/inventory_app.py`).

## Rejected alternatives

Those of the parent design apply; the ones that bear on the gate:

- **A cache of the state with a staleness bound:** replicas would disagree for
  a while. One query on paused writes only is enough.
- **Checking in the route body:** the body is then already read and an upload
  already spooled.
- **Decorators with a dependency only:** the decorators take no
  `route_class_override`, and without `GateFirst` the body is read before the
  dependency runs.
