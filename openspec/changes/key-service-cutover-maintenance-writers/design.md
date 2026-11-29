# Design

Split out of `key-service-cutover-maintenance` on 29 Nov 2026 because that
change was too big for one build (#576). The decisions are those settled on
#564 and written in that change's `design.md`; this file keeps what a
builder of the writers needs.

## The helper

`maintenance.refuse_if_on_factory(session_factory)` opens a short session and
calls `maintenance.refuse_if_on`, which raises `maintenance.MaintenanceOn`
(message `maintenance: writes are paused, retry later`). A helper over a
factory exists because most writers hold a session factory, not a session.
`refuse_if_on` and the state it reads are the maintenance change's and are not
touched here.

## Where it is called

Before the first write of each unit, and always **outside** any
`try`/`except Exception` that would turn it into a per-item failure:

| Module (entry point) | Where |
|---|---|
| `reprocess.py` (behind `POST /reprocess`) | start of `run`, and before each document, before the per-document `try` (so no `note_failure` record is written) |
| `backfill_pseudonyms.py` (`wordsworth-backfill-pseudonyms`) | start of `run` when not a dry run, and before each document's transaction |
| `ingest_corpus.py` (`wordsworth-ingest`) | start of `ingest_corpus`, before any backend is built, and before each document |
| `ingest_manifest.py` (`wordsworth-ingest --manifest`) | start of `ingest_manifest_corpus`, before any backend is built, and before each entry |
| `delete_cli.py` (`wordsworth-delete`) | start of `run` and `run_dossier` when not a dry run, and before each document in `run` |
| `seal_originals.py` (`wordsworth-seal-originals`) | start of `run` when not a dry run, and before each object, before the per-object `try` |

Each CLI `main` turns `MaintenanceOn` into the message on stderr and exit
code 75 (`EX_TEMPFAIL`). Inside `POST /reprocess` the HTTP app-level handler
of the maintenance change maps it to the 503. Documents committed before the
check stay committed; nothing after it is written.

A `--dry-run` is not refused, because it writes nothing.

## Choices and rejected alternatives

- **The same check as the routes, not a second mechanism.** Rejected: a lock
  file or an environment flag read by the CLIs; it would be a second source of
  the state and would not follow the key-lifecycle stream.
- **Check per unit, not only at the start.** A long run that began before `on`
  must not start new documents after it. Rejected: start-only, which leaves a
  multi-hour ingest writing through the copy.
- **Outside the per-item `try`.** Inside it, `MaintenanceOn` would be recorded
  as one failed document and the run would go on to the next, and for
  `reprocess` would write a `note_failure` audit record while paused.
- **`ingest_existing.py` is not guarded.** Its `deliver` adds only a dossier
  membership, which the switch does not copy, and it is reached only through
  `POST /ingest`, which the route gate refuses before anything is read.
- **Not guarded**, because they write no key, mapping, registry, role,
  group-mapping or grant row: `wordsworth-release-deleted-keys`,
  `wordsworth-sealed-orphans`, `wordsworth-dedupe`,
  `wordsworth-backfill-dossier`, `wordsworth-dossier-*`,
  `wordsworth-backfill-filenames`, `wordsworth-backfill-passages`,
  `wordsworth-measure-combinations`, `wordsworth-access-preflight` and
  `wordsworth-init`.

## In flight

A run that passed its check before `on` committed finishes the unit it is in
(the current document or object). This change only guarantees that nothing
starts a new unit after `on`; how long the migration waits is the switch's.

## Testing without a network

`ingest_corpus` and `ingest_manifest_corpus` build their backends after the
check, so a test calls each function with maintenance on and gets the refusal
without any backend. Each test calls its writer at the start-of-run check
point.

## Docs and roadmap

Code without docs fails CI, so the docs named in `tasks.md` change in the same
build. The roadmap item stays `open`: maintenance mode is a step, not the
cutover.
