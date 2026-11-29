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
writes while reads stay up. This change builds the mechanism only. Nothing
turns it on for a migration yet.

It is part of ADR-0009 migration step 2: the seam and this change
(independent of each other), then the switch, then the drop.

## What changes

- **One shared check**, `maintenance.refuse_if_on`. It is used by 17 named
  HTTP routes and by the module and CLI writers of key state. While it is on,
  ingest, reprocessing, dataset pseudonymisation, document and dossier
  deletion, and role, group-mapping and grant changes through the API or the
  console are refused, and nothing is written. Over HTTP the answer is 503
  with `Retry-After: 60` and a detail naming maintenance, given before the
  body is read. A command exits 75.
- **Reads stay up**: search, the console's pages and reveal.
- **State from the append-only trail**: the latest
  `maintenance_entered`/`maintenance_left` event in `key_lifecycle_events`,
  read on every check without a cache. Every replica follows without a
  restart. Off by default. No new table.
- **A command**, `wordsworth-maintenance on|off|status`, documented in
  `docs/reference/cli.md`. It is a server-side script like `wordsworth-delete`,
  because `wordsworth` itself is the stdlib HTTP client with no database
  access (see `design.md`).

## Build in two parts

The first builder run failed (215 turns, $14.88, #576) with tasks 1-3 done and
the rest cut off. The change is therefore built in two parts: part 1 is
§1-§3 of `tasks.md`, on branch
`habitat/builder/key-service-cutover-maintenance-20261129-111955-27607`; part 2
(a check of part 1, the docs and the roadmap) builds on that branch. The scope
and the decisions below do not change.

## Decisions (from #564, unchanged)

| Gap (architect, #564) | Decision | Where |
|---|---|---|
| State "from the latest audit record" impossible (`audit_records.document_id` NOT NULL) | Derived from the key-lifecycle stream, read without a cache | design "State" |
| An env flag cannot be switched from a script | `wordsworth-maintenance on\|off\|status` (odin: a command, state in the database) | design "The command" |
| Paused set not enumerated; console contradiction; `/datasets/pseudonymize` | 17 routes listed by method and path; console pages stay up, the four console role writes are paused | design "What pauses" |
| CLI writers bypass a route-only pause | The same check in the module and CLI writers (odin), plus `seal_originals` and `ingest_manifest`; `ingest_existing` is covered by the `/ingest` gate | design "Writers outside a route" |
| Deletion not paused, so the copy must tolerate it | Deletion is paused (odin) | design "Deletion is paused" |

## Not in this change

Turning maintenance on for a migration, waiting for in-flight writes to
finish before a copy, the migration itself, and anything of the seam's
interface. They belong to `key-service-cutover-switch` and
`key-service-cutover-seam`.

## Depends on

Nothing that is not archived: `key-audit-in-postgres` (the key-lifecycle
stream), `api-corpus-read-gate` (`read_gate`, the route inventory) and
`ingest-requires-corpus-read` (`read_gate.GateFirst`). It does
not depend on `key-service-cutover-seam`, and the switch depends on both.
