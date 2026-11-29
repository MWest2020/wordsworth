# Design

Split from `key-service-cutover-seam` on 29 Nov 2026, after its builder ran out
of budget with the seam done and maintenance mode half done (#564). Every
decision below was settled on #564: by odin's decisions where the text says
so, and otherwise in the seam's amend (PR #574), marked "chosen in this
amend". It was reviewed there for buildability and passed the architect as
part of the seam.

## Why it exists, and why apart

The switch's migration copies key state and verifies it. Any write of that
state during the copy would make the copy inconsistent. So there is a mode in
which those writes are refused with a retryable answer that names maintenance,
while search, the console's pages and reveal keep working. It is built and
tested before the switch, which depends on it. It shares no code with the seam
(`key-service-cutover-seam`), so the two are separate builds; the builder ran
out of budget on 29 Nov when they were one (#564).

## State: derived from the key-lifecycle stream

Chosen in this amend, from the two options the architect named. The state is
the latest `maintenance_entered` or `maintenance_left` event in
`key_lifecycle_events`, appended with `key_audit_pg.append` (its own chain
lock, 4772). No event means off. The two action names are constants in
`maintenance.py` (not `key_audit.py`, which is at 199 lines). The payload is
`{}` and the actor is who switched. No new table, no column, no migration.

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
(empty, so off), so the existing route tests run unchanged. So "every replica follows at once"
holds without a staleness bound. Only paused writes pay for it. Reads do not
check.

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
  write one event. `on` and `off` commit and exit 0, also when the state was
  already the asked one; they then write nothing and say so.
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

## The refusal

The one shared check is `maintenance.refuse_if_on(session)`. It raises
`maintenance.MaintenanceOn`, whose message is
`maintenance: writes are paused, retry later`.

- **HTTP:** status `503`, header `Retry-After: 60`, body `{"detail":
  "maintenance: writes are paused, retry later"}`. This is the same answer for
  API and console routes. `503` with `Retry-After` is what the `wordsworth`
  client already retries (`client.py`, `_retry_after`, capped at 60 s).
- **CLI:** the message on stderr and exit code `75` (`EX_TEMPFAIL`).

## What pauses: 17 routes

Every route that writes state the switch copies (keys, document keys,
mappings, the token registry, document registration, roles, group mappings,
grants):

| Method | Path | Writes |
|---|---|---|
| POST | `/ingest` | documents, keys, mappings, registry |
| POST | `/reprocess` | mappings, registry |
| POST | `/datasets/pseudonymize` | mappings, a registered dataset document |
| DELETE | `/documents/{document_id}` | removes keys, mappings, registry, grants (odin) |
| DELETE | `/dossiers/{dossier_id}` | the same per member document (odin) |
| POST | `/roles` | roles |
| PUT | `/roles/{name}/types` | roles |
| POST | `/roles/{name}/deactivate` | roles |
| POST | `/roles/{name}/activate` | roles |
| PUT | `/group-roles/{group}/{role}` | group mappings |
| DELETE | `/group-roles/{group}/{role}` | group mappings |
| POST | `/grants` | grants |
| POST | `/grants/{grant_id}/revoke` | grants |
| POST | `/console/roles` | roles |
| POST | `/console/roles/switch` | roles |
| POST | `/console/group-roles` | group mappings |
| POST | `/console/group-roles/delete` | group mappings |

**Not paused, on purpose:** every GET (search, hybrid, ask, export, state, the
console's pages, `/console/roles` and `/group-roles` reads included); reveal
and `reveal.pdf`; feedback, topics, topic labels, summaries, the console's
topic and combination writes; console login. None of these writes a row of the
kinds above. Feedback and reveal write document audit records, which the switch
does not copy. This settles the console contradiction: the console stays
reachable and its pages answer as before, while its four role writes refuse
like the API routes they mirror.

## How the HTTP gate works

- `read_gate.MaintenanceGate(session_factory)` is a `Gate` subclass named
  `maintenance`. Its call opens a short session and calls
  `maintenance.refuse_if_on`, turning `MaintenanceOn` into the 503 above.
  `read_gate.build(...)` gains a `session_factory` keyword, and `Gates` gains a
  `maintenance: Gate | None` field. It is `None` when there is no session
  factory; every paused route needs a database and is only mounted with one.
- **Registration.** In FastAPI 0.139 (`uv.lock`) the decorators
  (`app.post`, `router.post`, …) take no `route_class_override`; only
  `add_api_route` does. So each of the 16 paused routes now registered with a
  decorator is rewritten as one call,
  `app.router.add_api_route(path, endpoint, methods=[…], …the same keyword
  arguments as before…, dependencies=[…existing…, Depends(gates.maintenance)],
  route_class_override=read_gate.GateFirst)`, as `/ingest` already is (the
  `/ingest` registration in api.py, which only gains the dependency). The
  console routes use `router.add_api_route` the same way. That keeps one
  registration per route, so `count_registrations` and
  `registration_mismatch` (`tests/route_inventory.py`) still match.
  `console.build_router` and `console_roles.mount` gain a `maintenance`
  parameter that passes the gate to the four console role writes.
- **Order.** The maintenance gate is declared **last**. `GateFirst` runs the
  declared gates in order before FastAPI reads a form or JSON body, so a
  refused upload is never spooled. On a route that also declares a
  caller-right gate (`/ingest` and `/reprocess`: `corpus-read`;
  `/datasets/pseudonymize`: `grant-admin`), that gate's 403 comes first. On a
  route whose right is checked in its body (the two DELETE routes, the grant,
  role and group-role routes, and the four console role writes), the 503
  comes first. It tells an unauthorised caller only that writes are paused.
- `read_gate.gate_of` skips the maintenance gate, so the existing inventory
  checks keep seeing the caller-right gate. A new
  `read_gate.declares_maintenance(route) -> bool` reports it.
- `tests/route_rows.py`: `Row` gains `paused: bool = False`, set on exactly
  the 17 rows above. A new helper `paused_mismatch(routes)` returns the rows
  whose `paused` differs from `declares_maintenance(route)`, in either
  direction. `tests/route_inventory.py` (207 lines) and
  `tests/test_route_inventory.py` (201) are already over 200 lines, so the
  helper and its tests go in a new `tests/test_route_inventory_paused.py`. It
  asserts the mismatch is empty for the real app. Two reach tests prove the
  check bites: a scratch app with the gate removed from one paused route, and
  one with it added to an unpaused write, each give a non-empty mismatch (the
  pattern of `ungated_search_app` in `tests/inventory_app.py`).
- An app-level exception handler maps a `MaintenanceOn` raised inside a route
  (from the module checks below) to the same 503.
- The gate code lives in `maintenance.py` and `read_gate.py`. `api.py`,
  `console.py` and `console_roles.py` change only in the registrations and
  the parameter passing.

## Writers outside a route

odin decided that the same check guards the writers that do not pass a route
gate. Chosen in this amend, two more are guarded: `wordsworth-seal-originals`,
because it writes `document_keys`, which the switch copies, and the
`--manifest` path of `wordsworth-ingest` (`ingest_manifest.py`). The check is a
helper, `maintenance.refuse_if_on_factory(session_factory)`, which opens a
short session and calls `refuse_if_on`, because most writers hold a session
factory, not a session. It is called at the points below, before the first
write of each unit, and always **outside** any `try`/`except Exception` that
would turn it into a per-item failure:

| Module (entry point) | Where |
|---|---|
| `reprocess.py` (behind `POST /reprocess`) | start of `run`, and before each document, before the per-document `try` (so no `note_failure` record is written) |
| `backfill_pseudonyms.py` (`wordsworth-backfill-pseudonyms`) | start of `run` when not a dry run, and before each document's transaction |
| `ingest_corpus.py` (`wordsworth-ingest`) | start of `ingest_corpus`, before any backend is built, and before each document |
| `ingest_manifest.py` (`wordsworth-ingest --manifest`) | start of `ingest_manifest_corpus`, before any backend is built, and before each entry |
| `delete_cli.py` (`wordsworth-delete`) | start of `run` and `run_dossier` when not a dry run, and before each document in `run` |
| `seal_originals.py` (`wordsworth-seal-originals`) | start of `run` when not a dry run, and before each object, before the per-object `try` |

odin also named `ingest_existing.py`. It is not in the table: its `deliver`
only adds a dossier membership, which the switch does not copy, and it is
reached only through `POST /ingest`, which the route gate refuses before
anything is read.

Each CLI `main` turns `MaintenanceOn` into the stderr message and exit 75.
Documents committed before the check stay committed; nothing after it is
written. A `--dry-run` is not refused, because it writes nothing. Each
writer's test calls the function at its start-of-run check point, which
needs no network: `ingest_corpus` and `ingest_manifest_corpus` build their
backends after that check.

Not guarded, because they write no key, mapping, registry, role,
group-mapping or grant row: `wordsworth-release-deleted-keys` (a deleted
document's `object_key`), `wordsworth-sealed-orphans` (objects with no key
row), `wordsworth-dedupe`, `wordsworth-backfill-dossier`,
`wordsworth-dossier-*`, `wordsworth-backfill-filenames`,
`wordsworth-backfill-passages`, `wordsworth-measure-combinations` and
`wordsworth-access-preflight` (both read only), and `wordsworth-init`.

## In flight

A request or a run that passed its check before `on` committed finishes the
unit it is in (the request, or the current document). `on` does not wait for
it. How long the migration waits before it copies is the switch's to decide.
This change only guarantees that nothing starts a new unit after `on`.

## Deletion is paused

odin decided this: deletion removes keys and mappings the migration copies,
so pausing it means the switch's verification needs no tolerance for a
deletion in the middle of the copy. Reveal, search and the console's pages
stay up.
