# key-service-cutover-seam-callers

## Why

The builder of `key-service-cutover-seam` ran out of budget on #564: verdict
FAIL, 183 turns, $14.37, branch
`habitat/builder/key-service-cutover-seam-20261129-094620-747`. The architect
passed that change, so the design is buildable; the build was too big for one
run. This change is the remainder, split off so the next builder starts from
what is done and finishes the rest. In the channel's words: "whatever the
builder's summary and tasks.md show as not done".

What the builder's summary reports as done and test-verified: the
`KeyOperations` interface and both drivers, the configuration and
`check_startup()`, the contract, transaction, refusal and pin tests, the
maintenance state and command (`maintenance.py`, `maintenance_cli.py`, the
`wordsworth-maintenance` entry point), and in the HTTP gate `MaintenanceGate`,
`declares_maintenance`, `Row.paused` on all 17 rows and 13 of the 17 routes
rewired.

What it reports as not done, which is this change:

- the 4 console role-write routes (`/console/roles`, `/console/roles/switch`,
  `/console/group-roles`, `/console/group-roles/delete`) are not gated;
- none of the HTTP gate's tests exist (the paused-route inventory check, the
  per-route refusal test, body-unread, two replicas, reads stay up);
- the writers outside a route (§7 of the seam's tasks) are entirely undone;
- the docs (§8) and the roadmap line (§9) are undone;
- the existing suite, above all `tests/test_route_inventory.py`, was not re-run
  after the `api.py` rewrite, so that part is unverified, not known broken.

## What changes

Nothing new is designed. Everything below is already decided in
`key-service-cutover-seam/design.md`, and this change points at it rather than
copying it.

- **Finish the HTTP gate.** The maintenance gate, declared last, on the 4
  console role writes (`console.build_router` and `console_roles.mount` gain
  the `maintenance` parameter), and the full gate test set of the seam's §6.
  The existing route-inventory tests are re-run first, because the 13 rewired
  routes were never checked against them.
- **Guard the writers outside a route**: `reprocess.py`,
  `backfill_pseudonyms.py`, `ingest_corpus.py`, `ingest_manifest.py`,
  `delete_cli.py` and `seal_originals.py`, at the points in the seam's design
  table; exit 75 from each CLI `main`.
- **Docs and roadmap** as in the seam's §8 and §9.
- **Take stock of the branch.** The builder's branch is the starting point, not
  merged work: the first task is to check what it really holds against the
  summary above.

## Depends on

`key-service-cutover-seam` built first. This change does not restate its
interface, drivers or maintenance state; it assumes them as built.

## Not in this change

Moving any caller (pipeline, reprocess, deletion, PDF routes) onto
`KeyOperations`, the migration, the switch of any operation to the service, and
the drop of the old tables. The seam change excludes the first of these and
assigns the rest to `key-service-cutover-switch` and `key-service-cutover-drop`;
this change does not widen that.

## Open questions

- **"Callers moved onto KeyOperations" and "the switch" were named as part of
  the remainder in the request that opened this change.** Neither is a task of
  `key-service-cutover-seam`: its proposal says no route is rewired to the
  interface, and the switch is `key-service-cutover-switch` (#565). Default:
  the remainder is what the seam's own tasks left undone, listed above; callers
  and the switch stay with `key-service-cutover-switch`.
- **Who trims the seam change.** Its spec and tasks still hold the maintenance
  gate, writers, docs and roadmap, which are now also this change's scope.
  Default: the build of this change ticks those items in the seam's `tasks.md`
  as it finishes them, and the seam is archived once both are built. No
  requirement here depends on the answer.
- **The first summary was truncated in places.** Default: the builder checks
  the branch itself (first task) and treats a mismatch with the summary as a
  finding, not as a reason to redo finished work.
