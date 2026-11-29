# Tasks

Builds on `key-service-cutover-maintenance` (`maintenance.refuse_if_on`,
`MaintenanceOn`, the state, the command and the HTTP gate), which must be
merged first. Every new module stays at or under 200 lines (AGENTS.md); split
a test module before it passes 200. Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at one when Docker cannot run containers, and
check that none of the tests named here skipped.

## 1. Writers outside a route

- [ ] `maintenance.refuse_if_on_factory(session_factory)` opens a short session
      and calls `refuse_if_on`. Proved by: a test in
      `tests/test_maintenance_writers.py` that it raises `MaintenanceOn` with
      maintenance on and returns with it off.
- [ ] It is called at the points of the table in `design.md` in
      `reprocess.py`, `backfill_pseudonyms.py`, `ingest_corpus.py`,
      `ingest_manifest.py`, `delete_cli.py` and `seal_originals.py`, outside any
      per-item `try`/`except`. Each CLI `main` turns `MaintenanceOn` into the
      message on stderr and exit 75. Proved by: one test per writer in
      `tests/test_maintenance_writers.py`, calling it at its start-of-run check
      point with maintenance on: it raises (or, for a CLI `main`, exits 75)
      before any write, and the row counts of `documents`, `audit_records`,
      `pii_mappings`, `document_pseudonyms`, `document_keys`, `grants`, `roles`
      and `group_roles` are unchanged; for `seal_originals` the object store is
      unchanged too.
- [ ] The per-unit check does not become a per-item failure. Proved by: a test
      for `reprocess` and one for `seal_originals` that switch maintenance on
      between two units, and that the second unit raises and no `note_failure`
      or failure record is written.
- [ ] A `--dry-run` still reports. Proved by: a test that `wordsworth-delete
      --dry-run` with maintenance on exits 0 and prints its report.

## 2. Docs (code without docs fails CI)

- [ ] `docs/reference/architecture.md`: maintenance mode (state from the
      key-lifecycle stream, the 17 routes, the writers outside a route).
- [ ] `docs/how-to/key-service.md`: maintenance mode for the cutover (what
      pauses, what stays up, how a script switches it).
- [ ] `docs/reference/cli.md`: a `wordsworth-maintenance` section (on, off,
      status, `--actor`, the JSON line), and exit 75 in maintenance for
      `wordsworth-ingest` (also with `--manifest`), `wordsworth-delete`,
      `wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals`.
- [ ] `docs/reference/ingest.md`, `docs/how-to/grants.md` and
      `docs/how-to/deleting-documents.md`: the 503 in maintenance, before the
      body is read.

Proved by: each file contains the text it is named for (a Grep for
`maintenance` in each of the six files finds it), and the CI docs check passes
on the build's PR.

## 3. Roadmap

- [ ] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified" says maintenance mode is built, with the build
      PR as evidence; the item stays `open`. Proved by: the file parses as
      YAML and the item's status is still `open`.
