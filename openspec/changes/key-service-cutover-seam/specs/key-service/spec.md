## ADDED Requirements

### Requirement: Both kinds of driver implement one interface of operations

wordsworth's in-process driver and its key service driver SHALL implement the
same interface of three operations: `pseudonymise(document_id, domain, items)`
returning one token per item in item order, `open_original(document_id,
object_key, purpose)` returning the original's plaintext, and
`delete_document(document_id)` returning the counts of keys, tokens, mappings
and grants removed. The interface SHALL NOT be `KeyProvider` or
`MappingStore`. Reveal and seal are not part of it. A service driver SHALL
expose no operation that returns key material or ciphertext. In both drivers
wordsworth SHALL read the sealed bytes of an original from its own object
store. `purpose` SHALL be one of a fixed list equal to the key service's, and
any other purpose SHALL be refused before anything is read or sent.

Both drivers SHALL raise the same exception for the same refusal: an unknown
object key or another document's object key, sealed bytes that do not open,
and a purpose outside the list. The refusals only the service can give (a
domain conflict, a deleted document, a rate limit, any other refusing status)
and the service being unreachable SHALL each have their own exception.

The interface SHALL state a transaction contract. The in-process driver SHALL
work in the caller's database session, leave its mapping rows buffered for
the caller to store and link, and not commit, so its effect is rolled back
when the caller rolls back. A service driver SHALL commit in the key service's
own transaction before it answers, so its effect is not undone by a later
rollback of the caller. A caller SHALL NOT assume that an operation shares its
transaction.

The driver SHALL be chosen by configuration, with the in-process driver as
the default. While no caller is wired to the interface, selecting the service
driver SHALL refuse to start.

#### Scenario: One contract, both drivers

- **WHEN** the contract tests run against the in-process and the service
  driver with the same key vault
- **THEN** both return one token per item in item order, the same plaintext,
  the same deletion counts and the same exception for each shared refusal

#### Scenario: A purpose outside the list is refused before anything happens

- **WHEN** `open_original` is called with a purpose that is not on the list
- **THEN** both drivers refuse it without reading the object store or calling
  the key service

#### Scenario: The in-process driver rolls back with the caller

- **WHEN** an operation runs through the in-process driver and the caller then
  rolls back its transaction
- **THEN** the effect of the operation is gone

#### Scenario: The service driver does not roll back with the caller

- **WHEN** an operation has returned through the service driver and the caller
  then rolls back its own transaction
- **THEN** the effect of the operation stays in the key service

#### Scenario: Nothing configured changes nothing

- **WHEN** no driver is configured
- **THEN** wordsworth starts with the in-process driver and behaves as before

#### Scenario: An unknown driver refuses to start

- **WHEN** the configured driver is neither the in-process nor the service one
- **THEN** wordsworth refuses to start, names the value and does not fall back
  to another driver

#### Scenario: The service driver needs its URL and token

- **WHEN** the service driver is built without a key service URL or without a
  service token
- **THEN** building it fails with an error that names the missing setting and
  never contains the token

#### Scenario: The service driver is not selectable while nothing uses it

- **WHEN** wordsworth is started with the service driver selected and no caller
  is wired to the interface
- **THEN** it refuses to start and names the change that wires the driver in

### Requirement: Tokens are the same only while the key vault is the same

The key service and wordsworth share `Pseudonymizer` and `DurableKeyProvider`,
so the same value SHALL give the same token through either only when the
service holds the same keys (ids, material, scopes).

#### Scenario: The same vault gives the same token

- **WHEN** a value is pseudonymised in-process and, with the vault copied into
  the service's database, through the service
- **THEN** both tokens are equal

#### Scenario: A different key gives a different token

- **WHEN** one key's material in the service differs from wordsworth's
- **THEN** the token differs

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
