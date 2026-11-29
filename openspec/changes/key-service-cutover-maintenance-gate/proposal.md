# key-service-cutover-maintenance-gate

## Why

The HTTP gate, split out of `key-service-cutover-maintenance` (#576). That
change failed its build on size (215 turns, $14.88): it was too big for one
run. It was already amended once (PR #583) to leave the writers outside a
route to a follow-on. This change takes the HTTP gate out as a build of its
own, with the same design as the existing `design.md` of
`key-service-cutover-maintenance`.

The switch's migration copies key state and verifies the copy. A write of
that state during the copy makes it inconsistent, so the routes that write it
must refuse while maintenance is on, while reads stay up (#564).

## What changes

- `read_gate.MaintenanceGate` and `read_gate.declares_maintenance`: the gate
  that refuses a paused write with 503 and `Retry-After: 60`.
- **17 paused routes** refuse in maintenance, **before the request body is
  read**. Reads stay up.
- **Replicas follow without a restart**: the state is read on every check from
  the key-lifecycle stream, no cache.
- **The inventory-test plumbing and its tests**: `Row.paused`,
  `paused_mismatch`, `tests/test_route_inventory_paused.py`, and the other
  tests named in `tasks.md`.
- **The docs**: the maintenance section of `docs/reference/architecture.md`.

## Depends on

**Hard precondition:** this change builds only after
`key-service-cutover-maintenance` (#576) has been built and merged, because
`src/wordsworth/maintenance.py` (`is_on`, `refuse_if_on`, `MaintenanceOn`)
comes from that change. This change does not write that module.

## Amended after the first build failed

The architect's findings on the failed build (#584) are folded in: the
precondition above; the 17 no-write tests as one parametrised test over
(method, path) with an empty body; `MaintenanceGate` and
`declares_maintenance` in a new `read_gate_maintenance.py`, re-exported from
`read_gate`; and a fallback split in `tasks.md` if the budget runs out again.

## Not in this change

The state and the `wordsworth-maintenance` command (`maintenance.py`,
`maintenance_cli.py`), the writers outside a route, turning maintenance on
for a migration, and the migration itself. The first two belong to
`key-service-cutover-maintenance` and its successor
`key-service-cutover-maintenance-writers`; the rest to
`key-service-cutover-switch`.

## Open questions

- **Overlap with the parent's spec.** The existing
  `key-service-cutover-maintenance` spec, `tasks.md` §2 and `design.md`
  also describe the HTTP gate. Nothing decided here amends that change, so
  nothing here removes those requirements or tasks. Whoever amends the parent
  should drop §2 from it, or the gate will be built twice. Until then the
  requirement here has its own name, so the two specs do not collide at
  archive.
- **Other docs.** Only the `architecture.md` section was decided as docs for
  this change. `docs/reference/ingest.md`, `docs/how-to/grants.md` and
  `docs/how-to/deleting-documents.md` also describe the 503 in the parent's
  `tasks.md` §4; whether they move here or stay with the parent is not decided.
