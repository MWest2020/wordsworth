# Design

This design is self-contained. The parent `key-service-cutover-maintenance`
design no longer carries the gate sections (they are in PR #583's history);
do not go looking for them. It builds on `src/wordsworth/maintenance.py`,
which is on `main` (PR #590).

## The gate

`MaintenanceGate` and `declares_maintenance` live in a new module,
`read_gate_maintenance.py`, and are re-exported from `read_gate`, so the public
names `read_gate.MaintenanceGate` and `read_gate.declares_maintenance` do not
change. This keeps `read_gate.py` (161 lines today) under 200 lines without
trimming unrelated prose. `read_gate_maintenance` imports `Gate` from
`read_gate`, so `read_gate` re-exports the two names with an import at the
**bottom** of `read_gate.py` (`from .read_gate_maintenance import
MaintenanceGate, declares_maintenance  # noqa: E402,F401`), after `Gate` is
defined, which resolves the cycle. The precondition is hard: `maintenance.py` must
already be on `main` from `key-service-cutover-maintenance` (#576); this change
does not write it.

- `read_gate.MaintenanceGate(session_factory)` is a `Gate` subclass named
  `maintenance`. It sets its own `name` and does not need the parent's
  `allowed` callable. Its `__call__(self, request)` takes the request (and
  ignores it), because `GateFirst` calls `gate(request)` on every `Gate` it
  finds and FastAPI resolves it as a dependency the same way. The call opens a
  short session (`with self._session_factory() as session:`) and calls
  `maintenance.refuse_if_on(session)`, turning `MaintenanceOn` into
  `HTTPException(status_code=503, detail="maintenance: writes are paused, retry
  later", headers={"Retry-After": "60"})`. The same answer holds for API and console routes. The `wordsworth`
  client already retries 503 with `Retry-After`.
- `read_gate.build(...)` gains a `session_factory` keyword and `Gates` gains a
  `maintenance: Gate | None` field, `None` without a session factory.
- The state is read on every check, with no cache, so every replica follows
  without a restart. Only paused writes pay for the query; reads do not check.
- An app-level exception handler in `api.create_app`
  (`@app.exception_handler(maintenance.MaintenanceOn)`) maps a `MaintenanceOn`
  raised inside a route body to the same 503, header and detail. Nothing in
  this change raises it inside a route; the writers change does (reprocessing
  inside `POST /reprocess`), and a test here proves the handler with a scratch
  route that raises it.
- `api.py` passes `session_factory=session_factory` at the existing
  `read_gate.build(...)` call (around line 469). All 17 paused routes are
  already registered only when `session_factory is not None`, so
  `gates.maintenance` is never `None` where a paused route exists; no
  defensive branch is needed.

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
`console.build_router` and `console_roles.mount` gain a `maintenance=None`
keyword that passes the gate to the four console role writes; `api.py` passes
`maintenance=gates.maintenance` at the `build_router(...)` call (around line
520). In `console_roles.mount` the four writes (`POST /roles`,
`POST /roles/switch`, `POST /group-roles`, `POST /group-roles/delete`) become
`router.add_api_route(..., include_in_schema=False,
dependencies=[Depends(maintenance)],
route_class_override=read_gate.GateFirst)`; the `GET /roles` page stays as it
is. **Do not attach the gate at `include_router` level**:
`tests/route_inventory.py` falls back to the router's dependencies with a
plain `isinstance(..., read_gate.Gate)` check, so every console row would
start reporting `maintenance`. There stays one registration per route, so
`count_registrations` and `registration_mismatch` still match.

## Order

The maintenance gate is declared **last**. `GateFirst` runs the declared gates
in order before FastAPI reads a form or JSON body, so a refused upload is never
spooled. On a route with a caller-right gate (`/ingest` and `/reprocess`:
`corpus-read`; `/datasets/pseudonymize`: `grant-admin`) that gate's 403 comes
first. On a route whose right is checked in its body (the two DELETE routes,
the grant, role and group-role routes, the four console role writes) the 503
comes first and tells an unauthorised caller only that writes are paused.

## The inventory

`read_gate.gate_of` skips a `MaintenanceGate` instance (otherwise the rows
with `declared=False` would start reporting `maintenance`), so the existing checks keep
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

## Docs and stale statements

- `docs/reference/architecture.md`: a `## Maintenance mode` section after
  "The key-service seam": the gate, the 17 paused routes and what is
  deliberately not paused, the order against a caller-right gate, the 503
  before the body is read, reads staying up, and replicas following because
  the state is read fresh on every check. The writers change adds a paragraph
  on the writers outside a route to this section later; this change does not
  mention them beyond one line that they follow in
  `key-service-cutover-maintenance-writers`.
- `docs/reference/cli.md`, section `wordsworth-maintenance`: the bold
  sentence "**This change only records the state: nothing refuses a write
  yet.**" becomes false. Replace it with this sentence, literally (the
  writers change replaces it later by matching it): "**In maintenance the 17
  HTTP write routes answer 503 with `Retry-After: 60` (see [maintenance
  mode](architecture.md#maintenance-mode)); the command-line writers do not
  refuse yet.**" Change nothing else in that section.
- `src/wordsworth/maintenance.py`: the module docstring ("nothing calls
  `refuse_if_on` yet, so this change refuses no write") and the
  `refuse_if_on` docstring ("Nothing calls this in this change") become
  false. Reword both to say the HTTP gate (`read_gate_maintenance`) calls it
  and maps `MaintenanceOn` to 503. No code change in that module.

## Rejected alternatives

Those of the parent design apply; the ones that bear on the gate:

- **A cache of the state with a staleness bound:** replicas would disagree for
  a while. One query on paused writes only is enough.
- **Checking in the route body:** the body is then already read and an upload
  already spooled.
- **Decorators with a dependency only:** the decorators take no
  `route_class_override`, and without `GateFirst` the body is read before the
  dependency runs.
