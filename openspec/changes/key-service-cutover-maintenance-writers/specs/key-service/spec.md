## ADDED Requirements

### Requirement: Writers outside a route refuse in maintenance

While maintenance mode is on, the module and command-line writers of key state
SHALL use the same check as the HTTP routes. They are reprocessing, the
pseudonym backfill, corpus ingest (also from a manifest), document and dossier
deletion, and sealing of originals. Each SHALL check before its first write and
before each document or object, outside any per-item error handling, and SHALL
stop with exit code 75 and a message naming maintenance. What it committed
before the check SHALL stay committed, and nothing after it SHALL be written. A
dry run, which writes nothing, SHALL still report.

#### Scenario: A writer is refused at its start

- **WHEN** maintenance is on and one of these writers starts
- **THEN** it exits with code 75 before it writes, and the document, audit,
  mapping, key, grant and role rows are unchanged

#### Scenario: A writer stops at its next unit

- **WHEN** maintenance is switched on while a writer is between two documents
- **THEN** it stops before the next one, records no failure for it, and the
  documents it committed stay committed

#### Scenario: A dry run still reports

- **WHEN** maintenance is on and a deletion is run with `--dry-run`
- **THEN** it reports what it would delete and writes nothing
