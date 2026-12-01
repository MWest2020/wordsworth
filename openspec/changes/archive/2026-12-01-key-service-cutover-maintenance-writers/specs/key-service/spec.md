## ADDED Requirements

### Requirement: Writers outside a route refuse in maintenance

While maintenance mode is on, the module and command-line writers of key state
SHALL use the same check as the HTTP routes. They are reprocessing, the
pseudonym backfill, corpus ingest (also from a manifest), document and dossier
deletion, and sealing of originals. Each SHALL check before its first write and
before each document or object, outside any per-item error handling. What it
committed before the check SHALL stay committed, and nothing after it SHALL be
written. The command-line writers (`wordsworth-ingest`, also with
`--manifest`, `wordsworth-delete`, `wordsworth-backfill-pseudonyms` and
`wordsworth-seal-originals`) SHALL stop with exit code 75 and a message naming
maintenance. Reprocessing, which has no command and runs only inside
`POST /reprocess`, SHALL raise the same refusal, which the HTTP gate answers
with 503 and `Retry-After: 60`. A dry run, which writes nothing, SHALL still
report.

#### Scenario: A command-line writer is refused at its start

- **WHEN** maintenance is on and one of the command-line writers starts
- **THEN** it exits with code 75 and a message naming maintenance before it
  writes, and the document, audit, mapping, key, grant and role rows are
  unchanged

#### Scenario: Reprocessing is refused with the gate's 503

- **WHEN** maintenance is on and reprocessing reaches its check
- **THEN** it raises the maintenance refusal, writes no failure record, and
  `POST /reprocess` answers 503 with `Retry-After: 60`

#### Scenario: A writer stops at its next unit

- **WHEN** maintenance is switched on while a writer is between two documents
- **THEN** it stops before the next one, records no failure for it, and the
  documents it committed stay committed

#### Scenario: A dry run still reports

- **WHEN** maintenance is on and a deletion is run with `--dry-run`
- **THEN** it reports what it would delete and writes nothing
