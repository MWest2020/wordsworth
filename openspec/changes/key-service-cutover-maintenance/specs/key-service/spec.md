## ADDED Requirements

### Requirement: Maintenance state is derived from the key-lifecycle stream and switched by a command

wordsworth SHALL have a maintenance state, off by default. The state SHALL be
derived from the latest entering or leaving event in the append-only
key-lifecycle stream, which is shared by all replicas and read on every check
without a cache, so every replica sees a change without a restart. A command
SHALL turn the state on, turn it off and report it. Entering and leaving SHALL
be recorded with the actor and without any value, and only when the state
changes. A shared check SHALL refuse with a retryable error that names
maintenance while the state is on. This requirement does not yet pause any
write; the writers that use the check are specified by later changes.

#### Scenario: Off by default

- **WHEN** maintenance has never been switched on
- **THEN** the state is off and the shared check does not refuse

#### Scenario: Entering and leaving are recorded

- **WHEN** maintenance is switched on and later off
- **THEN** the key-lifecycle stream holds one entering and one leaving event
  with the actor and no value, and its chain verifies

#### Scenario: Switching to the state already held writes nothing

- **WHEN** maintenance is switched on while it is already on
- **THEN** the command succeeds and no further event is recorded

#### Scenario: The shared check refuses while on

- **WHEN** maintenance is on and the shared check is called
- **THEN** it raises the maintenance error, and when it is off it returns

#### Scenario: A command reports the state

- **WHEN** the status command runs
- **THEN** it prints whether maintenance is on or off, since when and by whom

#### Scenario: The command needs an actor

- **WHEN** the on or off command runs without an actor
- **THEN** it exits with a usage error and records nothing
