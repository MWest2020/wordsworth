# Design

Split from `key-service-cutover-seam` on 29 Nov 2026, after its builder ran out
of budget with the seam done and maintenance mode half done (#564). Every
decision below was settled on #564: by odin's decisions where the text says
so, and otherwise in the seam's amend (PR #574).

This change builds the state and the command only (the architect's size
finding on #576: one build of the whole mode hit 215 turns and $14.88). The
HTTP gate and the writers outside a route are not designed here; they move to
later changes. This change starts from `main`.

## Why it exists, and why apart

The switch's migration copies key state and verifies it. Any write of that
state during the copy would make the copy inconsistent. So there is a mode in
which those writes are refused with a retryable answer that names
maintenance, while search, the console's pages and reveal keep working. It is
built before the switch, which depends on it. It shares no code with the seam
(`key-service-cutover-seam`), so the two are separate builds.

## State: derived from the key-lifecycle stream

The state is the latest `maintenance_entered` or `maintenance_left` event in
`key_lifecycle_events`, appended with `key_audit_pg.append` (its own chain
lock, 4772). No event means off. The two action names are constants in
`maintenance.py`, not in `key_audit.py`: that file is at 199 lines and
AGENTS.md caps files at 200. The payload is `{}` and the actor is who
switched. No new table, no column, no migration.

Why: the architecture's rule is that state is derived from the append-only
trail (`documents.current_state` from the latest audit record), and entering
and leaving have to be recorded anyway. The document chain cannot hold the
event, because `audit_records.document_id` is a NOT NULL foreign key. The
key-lifecycle stream exists for exactly these document-less facts
(`models.py`, `KeyLifecycleEvent`). Rejected: a settings row (mutable state
beside an append-only record of the same fact, so two sources); an environment
flag (per process, read at start, needs a restart, can differ per replica).

**Read on every check, no cache.** `maintenance.is_on(session)` runs one query,
`SELECT action FROM key_lifecycle_events WHERE action IN (…) ORDER BY seq DESC
LIMIT 1` (on the indexed `action` column), read with `.scalars().first()`.
That is the shape the fake session in `tests/inventory_app.py` already answers
(empty, so off), so existing route tests will run unchanged when a later
change adds the gate. So "every replica follows at once" holds without a
staleness bound.

The switch's migration copies the key-lifecycle stream into the service. The
maintenance events go along with it; they carry no value.

## The command

odin decided a command with the state in the database. It is a server-side
console script, `wordsworth-maintenance` (entry point
`wordsworth.maintenance_cli:main` in `pyproject.toml`), run where wordsworth's
database is reachable, like `wordsworth-delete`:

```
wordsworth-maintenance on --actor <who>
wordsworth-maintenance off --actor <who>
wordsworth-maintenance status
```

- `main(argv: list[str] | None = None, *, session_factory=None) -> int`, as
  `delete_cli.main` does. Without `session_factory` it builds one from
  `wordsworth.db`.
- `switch_on` and `switch_off` first take the key-lifecycle chain lock
  (`SELECT pg_advisory_xact_lock(4772)`, as `key_audit_pg.append` does), then
  read the state, then append only if it changes, so two concurrent `on`s
  write one event. `on` and `off` commit and exit 0, also when the state
  was already the asked one; they then write nothing and say so.
- `status` prints one JSON line:
  `{"maintenance": "on"|"off", "since": "<ISO-8601 UTC>"|null, "actor": "<who>"|null}`,
  from the latest event.
- A usage error (for example `on` without `--actor`) is argparse's
  `SystemExit(2)`, and nothing is written.
- `--actor` is required for `on` and `off` and recorded as the event's actor.
  There is no further role check: the command removes nothing and refuses no
  read, and whoever can run it already holds wordsworth's database
  credentials.
- The switch's migration calls `maintenance.switch_on(session, actor=...)` and
  `switch_off` directly.

Why not `wordsworth maintenance …` as odin literally wrote it: `wordsworth`
(`client.py`) is the stdlib HTTP client with no database access. A subcommand
there would need a new HTTP admin route with its own authorisation, a new
surface this change does not need. The `wordsworth-<verb>` scripts are the
repo's precedent for a command that writes the database. The decision itself
(a command, state in the database, audited, off by default) is unchanged.

## The shared check

`maintenance.refuse_if_on(session)` raises `maintenance.MaintenanceOn`, whose
message is `maintenance: writes are paused, retry later`. Nothing calls it in
this change, so this change refuses nothing. Later changes map it to an
answer: 503 with `Retry-After: 60` over HTTP, and exit 75 (`EX_TEMPFAIL`)
from a command.

## Moved out of this change

Decided on #564 and unchanged, but built later: the 17 paused routes and
their gate, the app-level handler, the route-inventory checks, the six
writers outside a route, `refuse_if_on_factory`, and deletion being paused.
The earlier text of those sections is in git history (PR #583) for whoever
proposes them.

## In flight

A unit that passed its check before `on` committed would finish. `on` does not
wait for it. How long the migration waits before it copies is the switch's to
decide.
