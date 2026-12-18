## ADDED Requirements

### Requirement: With the service driver the key service alone performs pseudonymise, seal, open and delete

When wordsworth's callers are given the key service's driver (through
`key_operations_config.build_factory`), pseudonymise,
seal, open and delete SHALL go through the key service, and wordsworth SHALL
build no key provider, document-key unwrapper, Transit client or OpenBao
credential for those four operations. The in-process key provider of the
reveal route is excepted until reveal's own change. A failed service call
SHALL fail the operation; there SHALL be no fallback to the in-process
driver.

#### Scenario: A processed document's tokens come from the service

- **WHEN** a document is processed with the service driver
- **THEN** every token in its stored text was returned by the service's
  pseudonymise, and no mapping row is written in wordsworth's database

#### Scenario: The box map needs no decryption

- **WHEN** a document is processed with the service driver
- **THEN** its box map is built without any call that decrypts a mapping or
  returns a clear value

#### Scenario: The service is unavailable

- **WHEN** the key service answers 503 during processing
- **THEN** the document fails and nothing is pseudonymised in-process

### Requirement: The service setting refuses to start while reveal is in-process

`WORDSWORTH_KEY_OPERATIONS=service` SHALL refuse to start while reveal runs
in-process, because in-process reveal cannot resolve tokens the service
minted.

#### Scenario: Service mode before reveal moves

- **WHEN** wordsworth starts with `WORDSWORTH_KEY_OPERATIONS=service` and
  reveal is in-process
- **THEN** it refuses to start and names reveal's change

### Requirement: A rollback to in-process keeps what the service created

Rolling back from the service driver to in-process SHALL first copy back
every key, mapping, document key and token the service created after the
copy, and the in-process key part of every deletion the service performed,
verified like the copy.

#### Scenario: A token minted after the flip survives a rollback

- **WHEN** a document was processed through the service and the rollback copy
  has run
- **THEN** in-process reveal resolves that document's tokens
