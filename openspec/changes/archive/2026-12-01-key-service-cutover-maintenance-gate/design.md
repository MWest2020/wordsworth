# Design

This design is self-contained. The parent `key-service-cutover-maintenance`
design no longer carries the gate sections (they are in PR #583's history);
do not go looking for them. It builds on `src/wordsworth/maintenance.py`,
which is on `main` (PR #590).

## The gate

`MaintenanceGate` and `declares_maintenance` live in a new module,
`src/wordsworth/read_gate_maintenance.py`, and are re-exported from
`read_gate`, so the public names `read_gate.MaintenanceGate` and
`read_gate.declares_maintenance` hold. This keeps `read_gate.py` (161 lines
today) under 200 lines without trimming unrelated prose.

**The import cycle.** `read_gate_maintenance` needs `Gate` from `read_gate`,
and `read_gate` re-exports from `read_gate_maintenance`. Resolve it so either
module can be imported first: `read_gate.py` gets a module-level
`__getattr__(name)` that, for `"MaintenanceGate"` and
`"declares_maintenance"`, does `from . import read_gate_maintenance` and
returns the attribute (and raises `AttributeError` otherwise).
`read_gate_maintenance.py` does a plain `from .read_gate import Gate` at the
top. Inside `read_gate.py` itself, refer to the class through
`read_gate_maintenance` imported inside the function that needs it
(`build`), never at module top.

- `MaintenanceGate(session_factory)` is a `Gate` subclass. Its `__init__`
  calls `super().__init__("maintenance", "maintenance: writes are paused,
  retry later", lambda caller: True)` and keeps the session factory. Its
  `__call__(self, request: Request) -> None` takes the request typed as
  `fastapi.Request` (untyped, FastAPI would read `request` as a required query
  parameter and answer 422) and ignores it; `GateFirst` calls `gate(request)`
  on every `Gate` it finds and FastAPI resolves it as a dependency the same
  way. The call opens a short session (`with self._session_factory() as
  session:`) and calls `maintenance.refuse_if_on(session)`, turning
  `MaintenanceOn` into `HTTPException(status_code=503, detail="maintenance:
  writes are paused, retry later", headers={"Retry-After": "60"})`.
- `declares_maintenance(route) -> bool` reads `route.dependant.dependencies`
  for a `MaintenanceGate` instance (`False` when the route has no
  `dependant`).
- `read_gate.gate_of` skips the maintenance gate by name: `if
  isinstance(call, Gate) and call.name != "maintenance"`. Without the skip,
  a route with both gates could report `maintenance` instead of its
  caller-right gate.
- `read_gate.build(...)` gains a `session_factory=None` keyword, and `Gates`
  gains a last field `maintenance: Gate | None = None`: a `MaintenanceGate`
  when a session factory is given, `None` otherwise.
- `api.py` passes `session_factory=session_factory` at the existing
  `read_gate.build(...)` call (around line 469). The three routes of this
  change are registered only when `session_factory is not None`, so
  `gates.maintenance` is never `None` where they exist; no defensive branch.
- An app-level handler in `api.create_app`, spelled exactly
  `@app.exception_handler(maintenance.MaintenanceOn)` (with `from . import
  maintenance`; the writers change checks for that spelling), maps a
  `MaintenanceOn` raised inside a route body to the same 503, header and
  detail. Nothing in this change raises it inside a route; the writers change
  does (reprocessing inside `POST /reprocess`). A test here proves the handler
  with a scratch route that raises it.
- The state is read on every check, with no cache, so every replica follows
  without a restart. Only paused writes pay for the query; reads do not check.

## What pauses in this change: three upload routes

`POST /ingest`, `POST /reprocess`, `POST /datasets/pseudonymize`.

The other 14 paused routes (`DELETE /documents/{document_id}`,
`DELETE /dossiers/{dossier_id}`, the role, group-role and grant writes and the
four console role writes) are `key-service-cutover-maintenance-gate-routes`.
Do not touch them here.

## Registration

- `POST /ingest` is already one `app.router.add_api_route(...)` call with
  `route_class_override=read_gate.GateFirst` (around line 1211). It only
  gains `Depends(gates.maintenance)` after `Depends(gates.corpus_read)` in its
  `dependencies`.
- `POST /reprocess` (decorator around line 1224) and
  `POST /datasets/pseudonymize` (decorator around line 1267) are each
  rewritten as one `app.router.add_api_route(path, endpoint, methods=[...],
  ...)` call with the same keyword arguments as the decorator,
  `dependencies=[<the existing caller-right gate>, Depends(gates.maintenance)]`
  and `route_class_override=read_gate.GateFirst`. Use `app.router`:
  `FastAPI.add_api_route` itself has no `route_class_override` argument.

There stays one registration per route, so `count_registrations` and
`registration_mismatch` in the inventory tests still match.

## Order

The maintenance gate is declared **last**. `GateFirst` runs the declared gates
in order before FastAPI reads a form or JSON body, so a refused upload is never
spooled. On these three routes the caller-right gate's 403 comes first
(`/ingest` and `/reprocess`: `corpus-read`; `/datasets/pseudonymize`:
`grant-admin`).

## The inventory

`tests/route_rows.py`: `Row` gains `paused: bool = False` (with a one-line
comment), true on exactly the three rows above in this change.
`paused_mismatch(routes, rows=ROWS)` returns the rows whose `paused` differs
from `read_gate.declares_maintenance(found.route)`, in either direction. As
`tests/route_inventory.py` (207 lines) and `tests/test_route_inventory.py`
(201) are over 200 lines, neither grows: the helper and its tests go in a new
`tests/test_route_inventory_paused.py`. Two reach tests show the check bites,
built like `_rebuilt_ingest_app` in `tests/inventory_app.py`:

- gate missing: `POST /ingest` rebuilt with only its corpus-read dependency
  (`_rebuilt_ingest_app(dependencies=[<the corpus-read Depends lifted off the
  real route>])`) gives a mismatch naming `/ingest`;
- gate surplus: `POST /documents/{document_id}/feedback` rebuilt as an
  `APIRoute` with the maintenance gate instance lifted off the real `/ingest`
  route's dependant gives a mismatch naming it.

## Existing tests with stand-in sessions

Every request to `POST /ingest` now opens a session and queries
`key_lifecycle_events`. `tests/test_ingest_endpoint.py::_wired_app` passes
`session_factory=object()`, which cannot be called, so its two `POST /ingest`
tests would answer 500 instead of 400. Pass `inventory_app._FakeSession`
there instead (it answers `execute(...)` with an empty result, so maintenance
reads as off). The other `create_app(session_factory=object(), ...)` calls in
that file only list routes and stay as they are.

`POST /reprocess` now has `GateFirst`, so its corpus-read gate runs before
FastAPI parses the JSON body (as on `/ingest`). In
`tests/test_read_gate_writes.py`,
`test_a_body_that_is_not_json_is_422_for_anyone_and_changes_nothing` sends
malformed JSON as `derde` and expects 422 for `POST /reprocess`; it now gets
the corpus-read 403. That is the intended order, not a regression: take
`("POST", "/reprocess")` out of that test's parametrize and add a test next to
it that the same malformed request to `POST /reprocess` answers 403 with
`CORPUS_READ` and changes nothing (`world.snapshot()` equal before and after).

These are the only existing failures: a full-suite run against the second
build's partial branch (gate on all 17 routes) failed exactly these three
tests here plus 17 grant tests that belong to
`key-service-cutover-maintenance-gate-routes`.

## Docs and stale statements

- `docs/reference/architecture.md`: a `## Maintenance mode` section after
  "The key-service seam": the gate and its 503 with `Retry-After: 60`, the
  three upload routes paused here, the order against a caller-right gate, the
  503 before the body is read, reads staying up (nothing but a paused route
  checks), replicas following because the state is read fresh on every
  check, and the inventory's `paused` flag. End it with one line: the other
  paused routes follow in `key-service-cutover-maintenance-gate-routes`, the
  writers outside a route in `key-service-cutover-maintenance-writers`.
- `docs/reference/cli.md`, section `wordsworth-maintenance`: the bold
  sentence "**This change only records the state: nothing refuses a write
  yet.**" becomes false. Replace it with this sentence, literally (later
  changes match it): "**In maintenance the paused HTTP write routes answer
  503 with `Retry-After: 60` (see [maintenance
  mode](architecture.md#maintenance-mode)); the command-line writers do not
  refuse yet.**" Change nothing else in that section.
- `src/wordsworth/maintenance.py`: the module docstring ("nothing calls
  `refuse_if_on` yet, so this change refuses no write") and the
  `refuse_if_on` docstring ("Nothing calls this in this change") become
  false. Reword both to say the HTTP gate (`read_gate_maintenance`) calls it
  and maps `MaintenanceOn` to 503. No code change in that module.
- `src/wordsworth/maintenance_cli.py`: the module docstring ("This change
  only records the state (`maintenance.py`); nothing refuses a write yet")
  becomes false. Reword it the same way. No code change.

## Rejected alternatives

- **A cache of the state with a staleness bound:** replicas would disagree for
  a while. One query on paused writes only is enough.
- **Checking in the route body:** the body is then already read and an upload
  already spooled.
- **Decorators with a dependency only:** the decorators take no
  `route_class_override`, and without `GateFirst` the body is read before the
  dependency runs.
- **All 17 routes in one build:** the second build had spent $5.38 on the
  source code alone, and about 15 existing tests with stand-in sessions break
  on the grant routes; a review estimated $12-18 for the whole, over one
  run's budget. Split along the fallback line this change already carried.
