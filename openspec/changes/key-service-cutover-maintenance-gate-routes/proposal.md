# key-service-cutover-maintenance-gate-routes

## Why

The second half of the HTTP gate for maintenance mode, split out of
`key-service-cutover-maintenance-gate` on 30 Nov 2026 (PR #593). That change
builds `read_gate.MaintenanceGate` and puts it on the three upload routes; a
review estimated all 17 routes at $12-18 for one run, over one builder run's
budget, because about 15 existing tests with stand-in sessions also break on
the grant routes. This change puts the same gate on the other 14 routes.

The reason is #564's: the switch's migration copies key state and verifies
the copy. Deleting a document or dossier, or writing a grant, role or
group-role mapping during the copy makes it inconsistent, so those writes
refuse while maintenance is on, while reads stay up. Deletion is paused
(odin), so the migration's verification needs no tolerance for a deletion
mid-copy.

## What changes

- **14 more paused routes** refuse in maintenance with 503 and
  `Retry-After: 60`, before the body is read: the two deletions, the six role
  and group-role writes, the two grant writes, and the four console role
  writes.
- **The console's role writes**: `console.build_router` and
  `console_roles.mount` take the gate; the console pages stay up.
- **Tests**: `Row.paused` on the 14 rows, one parametrised test over all 17
  paused rows, the order for routes checked in their body, reads staying up
  (search, console pages, reveal) with maintenance on, and the existing tests
  whose stand-in sessions cannot answer the gate's query.
- **Docs**: the `## Maintenance mode` section of
  `docs/reference/architecture.md` lists all 17 routes.

## Depends on, and what depends on it

**Builds only after `key-service-cutover-maintenance-gate` is merged.** It
uses `read_gate.MaintenanceGate`, `Gates.maintenance`, `Row.paused`,
`paused_mismatch` and the architecture section from that change. If
`src/wordsworth/read_gate_maintenance.py` is not on `main`, stop and report
blocked; do not build the gate here.

**Then `key-service-cutover-maintenance-writers`** builds, after this change is
merged.

## Not in this change

The gate itself and the three upload routes
(`key-service-cutover-maintenance-gate`), the state and the command
(`key-service-cutover-maintenance`), the writers outside a route
(`key-service-cutover-maintenance-writers`), and the migration
(`key-service-cutover-switch`).
