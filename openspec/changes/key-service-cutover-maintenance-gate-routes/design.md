# Design

Self-contained for what this change builds. It uses, from
`key-service-cutover-maintenance-gate` (on `main` before this builds):
`read_gate.MaintenanceGate`, `read_gate.declares_maintenance`,
`Gates.maintenance` (never `None` where these routes exist: all 14 are
registered only when `session_factory is not None`), `read_gate.GateFirst`,
`Row.paused` in `tests/route_rows.py`, `paused_mismatch` in
`tests/test_route_inventory_paused.py`, and the `## Maintenance mode`
section of `docs/reference/architecture.md`. Do not change the gate itself.

## The 14 routes

In `src/wordsworth/api.py` (decorators; line numbers as on `main` when this
was written, the path is what counts):

| Route | Decorator at about |
|---|---|
| `DELETE /documents/{document_id}` | 798 |
| `DELETE /dossiers/{dossier_id}` | 822 |
| `POST /roles` | 1622 |
| `PUT /roles/{name}/types` | 1642 |
| `POST /roles/{name}/deactivate` | 1665 |
| `POST /roles/{name}/activate` | 1679 |
| `PUT /group-roles/{group}/{role}` | 1714 |
| `DELETE /group-roles/{group}/{role}` | 1732 |
| `POST /grants` | 1767 |
| `POST /grants/{grant_id}/revoke` | 1843 |

In `src/wordsworth/console_roles.py` (`mount`): `POST /roles`,
`POST /roles/switch`, `POST /group-roles`, `POST /group-roles/delete`
(mounted under the `/console` prefix).

**Not paused, on purpose:** every GET, reveal and `reveal.pdf`, feedback,
topics, topic labels, summaries, the console's topic and combination writes,
console login, and the console's `GET /roles` page.

## Registration

- Each of the ten `api.py` routes is rewritten from its decorator to one
  `app.router.add_api_route(path, endpoint, methods=[...], ...)` call after
  the function definition, with the decorator's keyword arguments unchanged,
  `dependencies=[<existing dependencies, if any>, Depends(gates.maintenance)]`
  and `route_class_override=read_gate.GateFirst`. Use `app.router`:
  `FastAPI.add_api_route` has no `route_class_override`. The maintenance gate
  is always the last dependency.
- `console.build_router` gains a keyword `maintenance=None` and passes it to
  `console_roles.mount`, which gains the same keyword. `api.py` passes
  `maintenance=gates.maintenance` at the `build_router(...)` call (around line
  520). In `mount`, define
  `gated = dict(dependencies=[Depends(maintenance)],
  route_class_override=read_gate.GateFirst) if maintenance is not None else {}`
  once, and register each of the four writes with its own
  `router.add_api_route(path, endpoint, methods=["POST"],
  include_in_schema=False, **gated)` call after the function definition.
  Four separate calls, no helper function and no second decorator branch:
  the inventory's `count_registrations` counts call sites in the source text,
  so a helper (1 site) or an if/else with decorators (8 sites) breaks
  `registration_mismatch`. With `maintenance=None` the writes carry no
  dependency and no `GateFirst` (which would raise without a declared gate).
  The `GET /roles` page stays a decorator.
- **Do not attach the gate at `include_router` level**:
  `tests/route_inventory.py` falls back to the router's dependencies with a
  plain `isinstance(..., read_gate.Gate)` check, so every console row would
  start reporting `maintenance`.
- There stays one registration per route, so `count_registrations` and
  `registration_mismatch` still match.

## Order

On the 14 routes the caller's right is checked in the body (or, for the two
deletions, in `gates.delete` called from the body), so the 503 comes first and
tells an unauthorised caller only that writes are paused.

## Existing tests with stand-in sessions

Every request to a paused route now opens a session and queries
`key_lifecycle_events`. Test stand-ins without `execute` break. Known on
`main`: the `_FakeSession` classes in `tests/test_grant_api.py` and
`tests/test_grant_revoke_actor.py`. Give each an `execute(self, *a, **kw)`
that returns an empty result, as `tests/inventory_app.py`'s `_FakeSession` /
`_EmptyResult` do (import `_EmptyResult` from `inventory_app` or copy its
three lines).
A full-suite run against the second gate build's partial branch (gate on all
17 routes) failed exactly 15 tests in `tests/test_grant_api.py` and 2 in
`tests/test_grant_revoke_actor.py` for this half; no other file. Fix the
stand-ins, not the assertions.

## Docs

`docs/reference/architecture.md`, section `## Maintenance mode`: the list of
paused routes grows from the three upload routes to all 17, with the "not
paused, on purpose" list above and the order for routes checked in their
body. The gate change ended the section with one line pointing at this
change and at `-writers`: remove only the part about this change and keep
the pointer to `key-service-cutover-maintenance-writers`.
The `cli.md` sentence written by the gate change ("the paused HTTP write
routes") needs no change.
