# Tasks

**Order, hard.** Builds only after `key-service-cutover-maintenance` (merged,
PR #590), `key-service-cutover-maintenance-gate` and
`key-service-cutover-maintenance-gate-routes` are merged. Check first:
`grep -n "MaintenanceOn" src/wordsworth/api.py` finds an
`exception_handler(...MaintenanceOn)` line, and
`grep -n "maintenance" src/wordsworth/console_roles.py` finds the console
gate. If either finds nothing, stop and report blocked; do not build the gate
here.

Every name, check point and doc edit is in `design.md`. Every module stays at
or under 200 lines (AGENTS.md); `reprocess.py` gets at most three lines
(`design.md` "Line budget"). Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at a private one (`postgresql+psycopg://`
scheme, see AGENTS.md) when Docker cannot run containers, and check that none
of the tests named here skipped.


**No scratch files.** Verify with tests, not with ad-hoc scripts left in the
tree: before finishing, `git status --porcelain` shows only the files this
change names plus its new tests. A stray debug script (the third build of
`key-service-cutover-maintenance-gate` committed `.scratch_gate_check.py`)
is out of scope and fails the reviewer.

## 1. Writers outside a route

- [x] `maintenance.refuse_if_on_factory(session_factory)` opens a short session
      and calls `refuse_if_on`. Proved by: a test in
      `tests/test_maintenance_writers.py` that it raises `MaintenanceOn` with
      maintenance on and returns with it off.
- [x] It is called at both check points of the table in `design.md` in
      `reprocess.py`, `backfill_pseudonyms.py`, `ingest_corpus.py`,
      `ingest_manifest.py`, `delete_cli.py` and `seal_originals.py`, outside any
      per-item `try`/`except`. The `main` of `backfill_pseudonyms`,
      `ingest_corpus` (both branches; in the `--manifest` branch before
      `except Exception`), `delete_cli` and `seal_originals` turns
      `MaintenanceOn` into the message on stderr and exit 75. Proved by: in
      `tests/test_maintenance_writers.py`, with maintenance on, one test per
      command: `backfill_pseudonyms.main()`, `ingest_corpus.main([...])`,
      `ingest_corpus.main([..., "--manifest", ...])`, `delete_cli.main([...])`
      and `seal_originals.main([...])` each return 75 with the maintenance
      message on stderr; and a test that `reprocess.run(...)` raises
      `MaintenanceOn`. In each, the row counts of `documents`,
      `audit_records`, `pii_mappings`, `document_pseudonyms`, `document_keys`,
      `grants`, `roles` and `group_roles` are unchanged; for `seal_originals`
      the object store is unchanged too.
- [x] The per-unit check does not become a per-item failure. Proved by: in
      `tests/test_maintenance_writers_units.py`, a test for `reprocess.run` and
      one for `seal_originals.run` that switch maintenance on after the first
      unit (`design.md` "Testing without a network"): the first unit is
      committed, the run raises `MaintenanceOn` before the second, and: for
      reprocess, no `note_failure` audit record exists; for seal_originals,
      the first object is sealed (its key row has `sealed_at` set) and the
      second is not.
- [x] A `--dry-run` still reports. Proved by: in
      `tests/test_maintenance_writers_units.py`, a test that
      `delete_cli.main([..., "--dry-run"])` with maintenance on exits 0 and
      prints its JSON report. The document must exist (an unknown id puts an
      `error` in the report, which exits 1): create one with `pipeline.ingest`
      as `tests/test_delete_cli.py` does.
- [x] Size. Proved by: `wc -l` of every touched module at or under 200
      (`reprocess.py` at most 198), and `uv run ruff check src/ tests/` clean.

## 2. Docs (code without docs fails CI)

Additive edits only, exactly as listed in `design.md` "Docs":

- [x] `docs/reference/architecture.md`: the writers paragraph in the existing
      `## Maintenance mode` section.
- [x] `docs/reference/cli.md`: the sentence in `## wordsworth-maintenance`
      replaced, and one line each in `## wordsworth-ingest` and
      `## wordsworth-delete`. No new sections.
- [x] `docs/how-to/originals-encryption.md`, `docs/how-to/grants.md`,
      `docs/how-to/roles.md`, `docs/reference/ingest.md`,
      `docs/how-to/deleting-documents.md`: the lines named in `design.md`.
- [x] `docs/how-to/key-service.md`: a "Maintenance mode for the cutover"
      section.

Proved by: `grep -n -i maintenance` finds the new text in each of the eight
files; `grep -n "do not refuse yet" docs/reference/cli.md` finds nothing; the
exit codes documented match the tests; CI's docs gates pass on the build's
PR.

## 3. Roadmap

- [x] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified": move "the HTTP gate
      (key-service-cutover-maintenance-gate) and the writers' pause (-writers)"
      from "Still open" to "Built" (the gate built in two changes,
      `-gate` and `-gate-routes`), with their build PRs and this build's PR
      named; the evidence URL becomes this build's PR. The item stays
      `open` (the switch and the drop remain). Proved by: the file parses as
      YAML and the item's status is still `open`.
