## ADDED Requirements

### Requirement: Wiring the key operations to the service leaves reveal alone

Wiring pseudonymise, seal, open and delete to the key service SHALL NOT change
the reveal routes, their driver, their statuses or their authorisation. A
reveal that needs a signed identity is a separate change, after the question
of callers without a signed assertion (#524).

#### Scenario: Reveal answers as before

- **WHEN** the other operations are wired to the key service's driver
- **THEN** the reveal routes use their in-process driver and answer exactly as
  before
