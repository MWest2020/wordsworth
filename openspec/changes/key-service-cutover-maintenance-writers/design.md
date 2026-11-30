# Design

Split out of `key-service-cutover-maintenance` on 29 Nov 2026 because that
change was too big for one build (#576). The decisions are those settled on
#564; this file restates everything a builder of the writers needs and does
not point elsewhere for it.

## Prerequisites on `main`

- `src/wordsworth/maintenance.py` (PR #590): `is_on`, `switch_on`,
  `switch_off`, `refuse_if_on(session)`, `MaintenanceOn` (message
  `maintenance: writes are paused, retry later`).
- `key-service-cutover-maintenance-gate`: `read_gate.MaintenanceGate` and,
  in `api.create_app`, an `@app.exception_handler(maintenance.MaintenanceOn)`
  that answers 503 with `Retry-After: 60`.
- `key-service-cutover-maintenance-gate-routes`: the gate on the other 14
  routes; the architecture section lists all 17.

This change builds only after all three are merged. If one is missing, stop
and report blocked.

## The helper

`maintenance.refuse_if_on_factory(session_factory)` opens a short session
(`with session_factory() as session:`) and calls `refuse_if_on(session)`,
which raises `MaintenanceOn`. A helper over a factory exists because most
writers hold a session factory, not a session. It is the only addition to
`maintenance.py`; `refuse_if_on` and the state it reads are not touched. Add
one line to the module docstring naming the writers as its other callers.

## Where it is called

Before the first write of each unit, and always **outside** any
`try`/`except` that would turn it into a per-item failure. Line numbers are
those on `main` at the time of writing; the function names are what counts.

| Module (entry point) | Start-of-run check | Per-unit check |
|---|---|---|
| `reprocess.py` (`run`, called only by `POST /reprocess`) | first statement of `run` | first statement inside the `for` loop, before the `try` (so no `note_failure` record is written) |
| `backfill_pseudonyms.py` (`wordsworth-backfill-pseudonyms`) | start of `run` when not `dry_run` | inside the `for` loop, before `with session_factory()`, when not `dry_run` |
| `ingest_corpus.py` (`wordsworth-ingest`) | in `ingest_corpus`, right after `session_factory = make_session_factory(engine)` and before the store, anonymizer, index and embedder are built | inside the `for pdf` loop, before `with session_factory()` |
| `ingest_manifest.py` (`wordsworth-ingest --manifest`) | in `ingest_manifest_corpus`, right after `session_factory = session_factory or make_session_factory(make_engine())` and before the store, anonymizer, index and embedder are built | before each `_advance` call: rewrite the final list comprehension as a `for` loop that checks, then appends |
| `delete_cli.py` (`wordsworth-delete`) | start of `run` and of `run_dossier` when not `dry_run` | inside `run`'s `for` loop, before `with session_factory()`, when not `dry_run` |
| `seal_originals.py` (`wordsworth-seal-originals`) | right after the `if dry_run: ... return` block, before the loop | inside the `for c in work` loop, before the `try` |

The manifest checks that run before the session factory (`require_homelab_backend`,
manifest load, sha256 comparison) read files only and stay where they are.
`wordsworth-seal-originals --verify` only reads and is not refused.

## The refusal

**Command-line writers: exit 75.** Each `main` catches `MaintenanceOn`,
prints its message (`str(exc)`) on stderr and returns 75 (`EX_TEMPFAIL`):

- `backfill_pseudonyms.main()` around its `run(...)` call.
- `ingest_corpus.main()` around **both** branches. In the `--manifest`
  branch the `except MaintenanceOn` clause goes **before** the existing
  `except Exception` (which would otherwise print "manifest run refused" and
  return 1).
- `delete_cli.main()` around the `run_dossier(...)` / `run(...)` calls.
- `seal_originals.main()` around its `run(...)` call.

**Reprocessing: 503.** `reprocess.py` has no `main` and no exit code. Its
`run` raises `MaintenanceOn`; inside `POST /reprocess` the gate change's
app-level handler answers 503 with `Retry-After: 60`. No change to `api.py`.

Documents committed before the check stay committed; nothing after it is
written. A `--dry-run` is not refused, because it writes nothing.

## Line budget

AGENTS.md caps a module at 200 lines. `reprocess.py` is at 195: add at most
three lines there (the import, e.g. `maintenance` added to the existing
`from . import audit, reprocess_counts` line, and the two calls) and no
comment lines, which keeps it at or under 198. The reason for the placement
lives in this design and in the docs, not in a comment. Splitting
`reprocess.py` is not in this change.
The other five modules have room (`backfill_pseudonyms.py` 83,
`ingest_corpus.py` 135, `ingest_manifest.py` 169, `delete_cli.py` 144,
`seal_originals.py` 126, `maintenance.py` 79). Test modules stay under 200
too: split the tests over `tests/test_maintenance_writers.py` and
`tests/test_maintenance_writers_units.py` (see `tasks.md`).

## Testing without a network

- `ingest_corpus` has no injectable session factory. Monkeypatch the
  module's `make_engine` and `make_session_factory`, as
  `tests/test_ingest_corpus.py` (`_wire_fake_backends`) does; the check
  comes before any backend is built, so no backend stand-in is needed for the
  refusal.
- `ingest_corpus.main([..., "--manifest", ...])` calls
  `ingest_manifest_corpus` without `session_factory=`, so for the exit-75
  test monkeypatch `wordsworth.ingest_manifest.make_engine` and
  `wordsworth.ingest_manifest.make_session_factory` (the names that module
  imports), as for `ingest_corpus`.
- `ingest_manifest_corpus` itself takes `session_factory=`. It calls
  `require_homelab_backend()` first, then `load_check` (a `check.json` next
  to the manifest) and the sha256 comparison: set
  `WORDSWORTH_BACKEND_ENV=homelab` with `monkeypatch.setenv`, and build the
  corpus directory with the helpers of `tests/test_ingest_manifest.py`
  (`_write_check`, `_write_manifest`, `_put_pdf`); import them from that
  module rather than copying them.
- `backfill_pseudonyms.main()` takes no argv: monkeypatch `sys.argv` and the
  module's `make_engine`/`make_session_factory`.
- `delete_cli.main` and `seal_originals.main` take `session_factory=`,
  `store=` (and `index=` / `keys=`) directly. `delete_cli.main` checks the
  actor's right **before** `run`, so a test must pass an authorised actor
  (`issuer_labels=[actor]`, as `tests/test_delete_cli.py` does) or it exits 1
  instead of 75. Its documents are made as in `tests/test_delete_cli.py`.
- For `seal_originals`, use the `keys` fixture pattern and the document set-up
  of `tests/test_seal_originals.py`; for `reprocess`, the helpers of
  `tests/reanon_helpers.py` (`anonymised_before_the_rule`, `with_the_rule`,
  `new_key_provider`), as the existing `tests/test_reprocess_*.py` use them.
- The per-unit tests (reprocess, seal_originals) switch maintenance on
  between two units by monkeypatching the per-unit worker
  (`reprocess.one`, `seal_originals.seal_one`) with a wrapper that calls the
  real one and then `switch_on` on a separate committed session.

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

## Docs

Code without docs fails CI. Every edit is **additive** to what is on `main`
after the two gate changes; do not rewrite what the earlier changes wrote.

- `docs/reference/architecture.md`: extend the existing `## Maintenance mode`
  section (written by the two gate changes) with a paragraph on the writers
  outside a route: the six writers, the two check points, exit 75 for the
  commands and 503 for reprocessing, the exclusions. Replace the gate's
  one-line pointer to this change with that paragraph.
- `docs/reference/cli.md`:
  - In the existing `## wordsworth-maintenance` section, the gate change
    wrote: "**In maintenance the paused HTTP write routes answer 503 with
    `Retry-After: 60` (see [maintenance mode](architecture.md#maintenance-mode));
    the command-line writers do not refuse yet.**" Keep its first half and
    replace "the command-line writers do not refuse yet" with: in maintenance
    `wordsworth-ingest` (also `--manifest`), `wordsworth-delete`,
    `wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals` stop
    with exit 75 and the message on stderr; a `--dry-run` still reports.
    Change nothing else in that section.
  - In the `## wordsworth-ingest` and `## wordsworth-delete` sections, one
    line each: exit 75 in maintenance.
  - `cli.md` has no section for `wordsworth-backfill-pseudonyms` or
    `wordsworth-seal-originals`; do not create one.
- `docs/how-to/originals-encryption.md`: next to the
  `wordsworth-seal-originals` commands, one line: exit 75 in maintenance
  (`--dry-run` and `--verify` still run).
- `docs/how-to/grants.md`: next to the `wordsworth-backfill-pseudonyms`
  commands (section "A token only resolves for its own document"), one line:
  exit 75 in maintenance (`--dry-run` still runs); and under "Issue" and
  "Revoke", one line each: `POST /grants` and `POST /grants/{grant_id}/revoke`
  answer 503 with `Retry-After: 60` in maintenance.
- `docs/how-to/roles.md`: one line that the role and group-role writes (API
  and console) answer 503 with `Retry-After: 60` in maintenance, while the
  console pages stay up.
- `docs/reference/ingest.md`: `POST /ingest` and `POST /reprocess` answer 503
  with `Retry-After: 60` in maintenance, before the upload is read;
  `wordsworth-ingest` exits 75.
- `docs/how-to/deleting-documents.md`: `DELETE /documents/{id}` and
  `DELETE /dossiers/{id}` answer 503 in maintenance; `wordsworth-delete`
  exits 75.
- `docs/how-to/key-service.md`: a short "Maintenance mode for the cutover"
  section: what pauses (17 routes, the writers), what stays up (search,
  console pages, reveal), and how a script switches it
  (`wordsworth-maintenance on|off|status --actor`).

## Roadmap

The roadmap item stays `open`: maintenance mode is a step, not the cutover.
