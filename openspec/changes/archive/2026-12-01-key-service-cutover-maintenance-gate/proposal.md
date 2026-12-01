# key-service-cutover-maintenance-gate

## Why

The HTTP gate, split out of `key-service-cutover-maintenance` (#576). That
change failed its build on size (215 turns, $14.88). This change builds the
gate itself and puts it on the three upload routes. The other 14 paused
routes follow in `key-service-cutover-maintenance-gate-routes`. Its
`design.md` is self-contained: the parent's design no longer holds the gate
sections, so a builder reads only this change.

The switch's migration copies key state and verifies the copy. A write of
that state during the copy makes it inconsistent, so the routes that write it
must refuse while maintenance is on, while reads stay up (#564).

## What changes

- `read_gate.MaintenanceGate` and `read_gate.declares_maintenance` (in a new
  `read_gate_maintenance.py`): the gate that refuses a paused write with 503
  and `Retry-After: 60`, and an app-level handler that maps a `MaintenanceOn`
  raised inside a route to the same 503.
- **The three upload routes** `POST /ingest`, `POST /reprocess` and
  `POST /datasets/pseudonymize` refuse in maintenance, **before the request
  body is read**, after their caller-right gate.
- **The inventory plumbing**: `Row.paused`, `paused_mismatch`,
  `tests/test_route_inventory_paused.py`, so the set of paused routes is
  declared and checked in both directions.
- **Existing tests the gate changes**: `tests/test_ingest_endpoint.py` (a
  stand-in session that cannot answer the gate's query) and one case in
  `tests/test_read_gate_writes.py` (`POST /reprocess` now answers its
  corpus-read 403 before parsing a malformed body).
- **The docs**: a `## Maintenance mode` section in
  `docs/reference/architecture.md`, and the statements this change makes
  false: one sentence in `docs/reference/cli.md` and the docstrings in
  `src/wordsworth/maintenance.py` and `src/wordsworth/maintenance_cli.py`.

## Depends on, and what depends on it

**Precondition, met:** `key-service-cutover-maintenance` (#576) is built and
merged (PR #590, commit ae998d7), so `src/wordsworth/maintenance.py` (`is_on`,
`switch_on`, `switch_off`, `refuse_if_on`, `MaintenanceOn`) is on `main`. This
change does not write that module; it only edits its docstrings.

**Order:** this change, then `key-service-cutover-maintenance-gate-routes`
(the other 14 routes), then `key-service-cutover-maintenance-writers`. Each
builds only after the one before it is merged.

## History

- First build (#584, 29 Nov): the architect failed it; its findings were
  folded in by PR #589.
- Second build (#584, 29 Nov): the architect passed it; the builder stopped
  after 58 turns and $5.38 because the account hit its weekly usage limit,
  not on the change. By then it had only written the source code for all 17
  routes. Its partial branch
  (`habitat/builder/key-service-cutover-maintenance-gate-20261129-134729-3579`)
  is not reused.
- Amended after that (PR #593): an independent review estimated the whole
  gate at $12-18 for one run, because about 15 existing tests with stand-in
  sessions also break, so the gate was split in two along the fallback line
  this change already carried: the gate and the three upload routes here, the
  other 14 routes in `key-service-cutover-maintenance-gate-routes`.

## Not in this change

The other 14 paused routes and the four console role writes
(`key-service-cutover-maintenance-gate-routes`); the state and the command
(`key-service-cutover-maintenance`); the writers outside a route
(`key-service-cutover-maintenance-writers`); turning maintenance on for a
migration and the migration itself (`key-service-cutover-switch`).

## Settled

- **Overlap with the parent's spec.** The parent was reduced to the state and
  the command, so nothing builds the gate twice and the deltas do not collide
  at archive.
- **Docs.** This change writes the architecture section and corrects the
  statements it makes false. The 503 in `docs/reference/ingest.md`,
  `docs/how-to/grants.md`, `docs/how-to/roles.md` and
  `docs/how-to/deleting-documents.md`, and `docs/how-to/key-service.md`, go
  to `key-service-cutover-maintenance-writers`.
