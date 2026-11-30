# key-service-cutover-maintenance-gate

## Why

The HTTP gate, split out of `key-service-cutover-maintenance` (#576). That
change failed its build on size (215 turns, $14.88): it was too big for one
run. It was already amended once (PR #583) to leave the writers outside a
route to a follow-on. This change takes the HTTP gate out as a build of its
own. Its `design.md` is self-contained: the parent's design no longer holds
the gate sections, so a builder reads only this change.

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
- **The docs**: the maintenance section of `docs/reference/architecture.md`,
  and the statements this change makes false: one sentence in
  `docs/reference/cli.md` and two docstrings in `src/wordsworth/maintenance.py`
  (see `design.md` "Docs and stale statements").

## Depends on, and what depends on it

**Precondition, met:** `key-service-cutover-maintenance` (#576) is built and
merged (PR #590, commit ae998d7), so `src/wordsworth/maintenance.py` (`is_on`,
`switch_on`, `switch_off`, `refuse_if_on`, `MaintenanceOn`) is on `main`. This
change does not write that module; it only edits two of its docstrings.

**Order:** `key-service-cutover-maintenance-writers` builds only after this
change is merged. It relies on the app-level `MaintenanceOn` handler built
here (reprocessing raises `MaintenanceOn` inside `POST /reprocess`) and extends
the docs written here.

## Amended after the first build failed

The architect's findings on the failed build (#584) are folded in: the
precondition above; the 17 no-write tests as one parametrised test over
(method, path) with an empty body; `MaintenanceGate` and
`declares_maintenance` in a new `read_gate_maintenance.py`, re-exported from
`read_gate`; and a fallback split in `tasks.md` if the budget runs out again.

## Amended after the second build failed

The second build (#584, 29 Nov) passed the architect and then stopped in the
builder after 58 turns and $5.38, because the account hit its weekly usage
limit ("You've hit your weekly limit"), not on the change and not on the
run's budget. Its partial branch
(`habitat/builder/key-service-cutover-maintenance-gate-20261129-134729-3579`,
code only, no tests or docs) is not reused: a new build starts from `main`.
The architect's notes from that run are folded in: the dangling reference to
the parent's design is gone, the two open questions are settled (below), the
`Gate.__call__(request)` signature and the "not at `include_router` level"
rule are written into `design.md`, and the test files are named so none passes
200 lines.

## Not in this change

The state and the `wordsworth-maintenance` command (`maintenance.py`,
`maintenance_cli.py`), the writers outside a route, turning maintenance on
for a migration, and the migration itself. The first two belong to
`key-service-cutover-maintenance` and its successor
`key-service-cutover-maintenance-writers`; the rest to
`key-service-cutover-switch`.

## Settled (were open questions)

- **Overlap with the parent's spec.** Settled: the parent
  `key-service-cutover-maintenance` was reduced to the state and the command
  (its `tasks.md` holds §1 and its cli docs, its spec delta only the state
  requirement), so nothing builds the gate twice and the deltas do not
  collide at archive.
- **Other docs.** Settled: this change writes the maintenance section of
  `docs/reference/architecture.md` and corrects the statements it makes false
  (`design.md` "Docs and stale statements"). The 503 in
  `docs/reference/ingest.md`, `docs/how-to/grants.md` and
  `docs/how-to/deleting-documents.md`, and `docs/how-to/key-service.md`, go to
  `key-service-cutover-maintenance-writers`, which also extends the
  architecture section with the writers.
