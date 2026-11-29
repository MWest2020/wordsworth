## ADDED Requirements

### Requirement: The console's role and group-mapping writes are paused in maintenance

While maintenance mode is on, the console's four role and group-mapping writes
(create or change a role, switch role, add a group mapping, delete a group
mapping) SHALL be refused like the API routes they mirror: status 503 with
`Retry-After`, a detail that names maintenance, nothing written, and before the
request body is read. The console's pages and every other read SHALL keep
answering as when maintenance is off.

#### Scenario: A console role write is refused in maintenance

- **WHEN** maintenance is on and a console role or group-mapping write arrives
- **THEN** it is refused with 503 and `Retry-After`, and no role or group
  mapping row changes

#### Scenario: Console pages stay up

- **WHEN** maintenance is on and a caller opens a console page
- **THEN** the page answers as when maintenance is off

### Requirement: Command-line writers of key state stop in maintenance

While maintenance mode is on, the command-line writers of key state
(`wordsworth-ingest`, also with `--manifest`, `wordsworth-delete`,
`wordsworth-backfill-pseudonyms`, `wordsworth-seal-originals`, and the reprocess
run) SHALL NOT start and SHALL NOT begin their next document or object. Each
command SHALL write a message that names maintenance on standard error and exit
with code 75. What a run committed before the check stays committed. A dry run
SHALL NOT be refused, because it writes nothing. The refusal SHALL NOT be
turned into a per-item failure record.

#### Scenario: A writer refuses to start

- **WHEN** maintenance is on and one of these commands starts without a dry run
- **THEN** it exits with code 75 before writing anything

#### Scenario: A writer stops between documents

- **WHEN** maintenance is switched on while a run is between two documents
- **THEN** the run stops before the next one, with exit code 75, and no failure
  record is written for it

#### Scenario: A dry run still reports

- **WHEN** maintenance is on and `wordsworth-delete` runs with `--dry-run`
- **THEN** it reports what it would remove and writes nothing

### Requirement: The route inventory records which routes are paused

The route inventory SHALL state for every route whether it is paused in
maintenance, and a check SHALL fail when a route's declaration and its inventory
row differ in either direction, so a new write cannot go unpaused, and a read
cannot be paused, without the inventory saying so.

#### Scenario: A paused route loses its gate

- **WHEN** the maintenance gate is removed from a route the inventory marks as
  paused
- **THEN** the check reports that route

#### Scenario: An unpaused write gains a gate

- **WHEN** the maintenance gate is added to a route the inventory does not mark
  as paused
- **THEN** the check reports that route
