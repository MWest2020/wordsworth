# key-service-cutover-maintenance

## Why

Split from `key-service-cutover-seam` on 29 Nov 2026 (#564). The architect
passed the seam with maintenance mode in it. The builder then ran out of
budget with the seam done and tested and maintenance mode half done. The two
share no code, so maintenance mode is its own build. Every decision in it was
settled on #564 (odin's decisions and the seam's amend, PR #574) and has not
changed.

The switch's migration (`key-service-cutover-switch`) copies key state into
the key service and verifies the copy. Any write of that state during the
copy makes the copy inconsistent, so wordsworth needs a mode that pauses those
writes while reads stay up. This change builds the state and the command only.
Nothing turns it on for a migration yet, and nothing refuses a write yet.

It is part of ADR-0009 migration step 2: the seam and this change
(independent of each other), then the switch, then the drop.

## What changes

- **State from the append-only trail**: `maintenance.is_on(session)` reads
  the latest `maintenance_entered`/`maintenance_left` event in
  `key_lifecycle_events` on every call, without a cache, so every replica
  follows without a restart. Off by default. No new table.
- **`maintenance.switch_on` / `switch_off`**: append the event under the
  key-lifecycle chain lock (4772), and only if the state changes. The two
  action constants live in `maintenance.py`.
- **`maintenance.refuse_if_on`** and `MaintenanceOn`: the shared check that
  later changes call. Nothing calls it yet.
- **A command**, `wordsworth-maintenance on|off|status`, documented in
  `docs/reference/cli.md`. It is a server-side script like `wordsworth-delete`,
  because `wordsworth` itself is the stdlib HTTP client with no database
  access (see `design.md`).

## Why it is smaller now

The first builder run (#576) did the whole mode in one build and failed at 215
turns and $14.88, cut off by turns and budget, not by a defect. The architect
(#576) then failed the amended change for three reasons, fixed here:

1. The part-1 branch is not in the build cage, which cannot fetch. This change
   starts from `main` and refers to no other branch.
2. `design.md` and `tasks.md` disagreed on where the two action constants
   live. `key_audit.py` is at 199 lines and AGENTS.md caps files at 200, so
   they go in `maintenance.py`.
3. Size. This change is the state and the command only.

## Open questions

- **The follow-on changes are not written yet.** The HTTP gate (the 17
  routes, a gate on them, the 503 with `Retry-After: 60`, the route-inventory
  checks) and the writers outside a route (the six module and CLI writers,
  exit 75) were moved out of this change. They are to be proposed as their own
  changes. Their names and their order are not decided here. Until they exist,
  maintenance mode refuses nothing.

## Decisions (from #564, unchanged)

| Gap (architect, #564) | Decision | Where |
|---|---|---|
| State "from the latest audit record" impossible (`audit_records.document_id` NOT NULL) | Derived from the key-lifecycle stream, read without a cache | design "State" |
| An env flag cannot be switched from a script | `wordsworth-maintenance on\|off\|status` (odin: a command, state in the database) | design "The command" |
| Paused set not enumerated; console contradiction; `/datasets/pseudonymize` | Decided on #564: 17 routes; built in a later change | not in this change |
| CLI writers bypass a route-only pause | Decided on #564 (odin): the same check in the writers; built in a later change | not in this change |
| Deletion not paused, so the copy must tolerate it | Decided on #564 (odin): deletion is paused; built in a later change | not in this change |

## Not in this change

The HTTP gate and the writers outside a route (moved out, see "Open
questions"), turning maintenance on for a migration, waiting for in-flight
writes to finish before a copy, the migration itself, and anything of the
seam's interface. The migration belongs to `key-service-cutover-switch`.

## Depends on

Nothing that is not archived: `key-audit-in-postgres` (the key-lifecycle
stream). It does not depend on `key-service-cutover-seam`, and the switch
depends on both.
