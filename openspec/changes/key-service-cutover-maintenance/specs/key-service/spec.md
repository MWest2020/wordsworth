## ADDED Requirements

### Requirement: Maintenance mode pauses writes of key state and keeps reads up

wordsworth SHALL have a maintenance mode, off by default. While it is on,
every write of state the cutover copies SHALL be refused with a retryable
answer that names maintenance, and nothing SHALL be written. Over HTTP that
answer is status 503 with `Retry-After`, and from a command it is exit code
75. The refused writes are ingest, reprocessing, dataset pseudonymisation,
document and dossier deletion, and role, group-mapping and grant changes
through the API or the console. Search, the console's pages and reveal SHALL
keep working. The routes and the command-line writers SHALL use one shared
check. Over HTTP the refusal SHALL come before the request body is read.

The mode SHALL be derived from the latest entering or leaving event in the
append-only key-lifecycle stream, which is shared by all replicas and read on
every check without a cache, so every replica follows without a restart. A
command SHALL turn it on, turn it off and report it. Entering and leaving SHALL
be recorded with the actor and without any value.

#### Scenario: A write is refused in maintenance

- **WHEN** maintenance is on and a document is ingested, reprocessed or
  deleted, or a role, group mapping or grant is changed
- **THEN** the request is refused with 503 before anything is written and the
  state is unchanged

#### Scenario: A command-line writer is refused in maintenance

- **WHEN** maintenance is on and a command-line writer of key state starts,
  or reaches its next document
- **THEN** it stops with exit code 75 before it writes, and what it committed
  before stays committed

#### Scenario: The refusal comes before the body is read

- **WHEN** maintenance is on and an ingest upload arrives
- **THEN** the refusal is sent before any of the upload is read

#### Scenario: Every replica follows the switch

- **WHEN** maintenance is switched on while two replicas run
- **THEN** both refuse writes at once, without a restart of either, and both
  accept them again once it is switched off

#### Scenario: Reads stay up

- **WHEN** maintenance is on and a caller searches, opens a console page or
  reveals
- **THEN** each answers as when maintenance is off

#### Scenario: Entering and leaving are recorded

- **WHEN** maintenance is switched on and later off
- **THEN** the key-lifecycle stream holds one entering and one leaving event
  with the actor and no value, and its chain verifies

#### Scenario: Off by default

- **WHEN** maintenance has never been switched on
- **THEN** writes are accepted as before
