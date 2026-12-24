# key-service Specification

## Purpose
Created by the change `key-service-skeleton`. ADR-0009 (accepted 2026-10-30, amended 2026-11-26): one service holds the keys,

## Requirements

### Requirement: The key service runs as its own process on its own database

The key-and-reveal service SHALL run as a separate process with its own
configuration and its own database, which the rest of wordsworth cannot read.
It SHALL refuse to start when it has no database configured, when its database
is the one wordsworth is configured with, or when its database holds a table
only wordsworth has. It SHALL NOT read wordsworth's settings module; it SHALL
read wordsworth's database URL from the environment only in order to refuse
it.

#### Scenario: Pointed at wordsworth's database

- **WHEN** the service or its init entrypoint is configured with wordsworth's
  database
- **THEN** it refuses to start, names the rule, and creates nothing

#### Scenario: A database that holds wordsworth's tables

- **WHEN** the configured database contains `audit_records` or
  `document_texts`
- **THEN** the service refuses to start

#### Scenario: wordsworth's settings are ignored

- **WHEN** both `WORDSWORTH_*` and `KEYSERVICE_*` values are set and differ
- **THEN** the service uses the `KEYSERVICE_*` values

#### Scenario: wordsworth's settings module is never read

- **WHEN** the service's tests run with wordsworth's `config.settings` made to
  raise on every access
- **THEN** they pass

### Requirement: The key service's schema is its own

The service SHALL create its schema from its own metadata, which SHALL
contain no table of wordsworth's metadata and no reference to any wordsworth
table. Its audit tables
SHALL be append-only. Tables whose rows the cutover copies from wordsworth
SHALL keep wordsworth's column names, types and nullability. State that only
the service has (counters, rate-limit windows) SHALL live in `service_state`,
not in a copy of a wordsworth table.

#### Scenario: Init creates only the service's tables

- **WHEN** the init entrypoint runs on an empty database
- **THEN** exactly the service's tables exist, including the token registry,
  and no wordsworth table does

#### Scenario: The audit cannot be changed

- **WHEN** an UPDATE or DELETE is issued on the service's audit tables
- **THEN** the database refuses it

#### Scenario: A drifted copy is caught

- **WHEN** a copied table's column differs in name, type or nullability from
  wordsworth's model
- **THEN** the drift test fails and names the column

### Requirement: Only an authenticated calling service reaches the API

Every `/v1` route SHALL require a service token from the configured set and
SHALL refuse a missing or unknown token with 401 before reading the request
body or the database. With no token configured, every `/v1` call SHALL be
refused. A service token SHALL identify a calling service, never a person.

#### Scenario: No token

- **WHEN** a `/v1` route is called without a service token or with an unknown
  one
- **THEN** the service answers 401 and reads nothing from its database

#### Scenario: Nothing configured means closed

- **WHEN** the service runs with no service token configured
- **THEN** every `/v1` call is refused with 401

### Requirement: Pseudonymising returns tokens and fills the service's registry

The key service SHALL turn a document's (type, value) pairs into tokens, store
the encrypted values, and register each returned token for that document in
its own registry. The response SHALL contain tokens only. The registry SHALL be
written only by the service's own pseudonymise (and by the cutover's verified
copy), SHALL never lose a token when a document is pseudonymised again, and
SHALL record each document's domain on first sight and refuse a different
domain afterwards. A batch SHALL hold at most the configured number of items.

#### Scenario: Tokens only

- **WHEN** a batch of values is pseudonymised for a document
- **THEN** the response holds one token per value and no value

#### Scenario: The token is registered for that document

- **WHEN** a value is pseudonymised for document A
- **THEN** its token is in the registry for A and for no other document

#### Scenario: A document keeps its domain

- **WHEN** a document first pseudonymised in domain A is pseudonymised in
  domain B
- **THEN** the service answers 409 and changes nothing

#### Scenario: A batch over the cap is refused

- **WHEN** a batch holds more items than the configured maximum
- **THEN** the service answers 422 and registers nothing

### Requirement: Only reveal returns a clear value

No route of the key service other than reveal SHALL return a clear value from
the mapping store, and reveal SHALL need a verified person.

#### Scenario: No value without a person

- **WHEN** a calling service uses every route of the service with only its
  service token
- **THEN** no response contains a clear value from the mapping store

### Requirement: Opening an original names a purpose, is audited and fails closed

Every opening of an original SHALL name a purpose from a fixed list and SHALL
be audited with that purpose. A wrapped key or sealed object that fails to
authenticate SHALL fail closed. Sealing SHALL record the document's domain on
first sight and refuse a different domain afterwards, as pseudonymising does.

#### Scenario: No purpose, no open

- **WHEN** an open names no purpose or one outside the list
- **THEN** it is refused with 422 and nothing is decrypted

#### Scenario: A tampered key fails closed

- **WHEN** the wrapped data key or the sealed object has been altered
- **THEN** the open is refused, no plaintext is returned, and the failure is
  audited

#### Scenario: Seal and open stay in separate modules within the line limit

- **WHEN** the service's originals routes are built
- **THEN** seal is in `api_originals.py` and open is in `api_open.py`, and
  every module of the change is at most 200 lines

#### Scenario: A sealed document keeps its domain

- **WHEN** a document first pseudonymised or sealed in domain A is sealed in
  domain B
- **THEN** the service answers 409 and changes nothing

### Requirement: Opening an original is rate-limited per calling service

Every opening of an original SHALL be subject to a rate limit per calling
service.

#### Scenario: A burst is refused

- **WHEN** a calling service opens originals faster than its limit
- **THEN** the excess is refused with 429, every refusal is counted in the
  metrics, and the audit records the burst once per caller per window with its
  count

### Requirement: Service-only state has one home outside the audit

State that only the key service has, the open-refusal counter and the rate-limit
window state, SHALL live in one table, `service_state`, SHALL NOT be derived
from the audit, and SHALL be guarded by a test that fails when such state
appears elsewhere.

#### Scenario: A counter outside the home is caught

- **WHEN** a table other than `service_state` gains a counter or window column
- **THEN** the service-state drift test fails and names the table

### Requirement: Volume metrics need the service token and are never rate-limited

The key service SHALL expose its open and refusal counters at `/v1/metrics`,
under the same service-token check as every other route, and SHALL NOT
rate-limit that route.

#### Scenario: Metrics without a token

- **WHEN** `GET /v1/metrics` is called without a valid service token
- **THEN** the service answers 401 and exposes no counter

#### Scenario: Scraping is never refused

- **WHEN** `/v1/metrics` is called repeatedly with a valid token
- **THEN** no call is answered 429

### Requirement: Deleting a document removes its keys, tokens, orphaned values and scoped grants

Deleting a document in the key service SHALL destroy its data keys, remove its
registry rows, every encrypted value no other document is registered for and
every grant scoped to that document, and keep only a tombstone with the
document's id and domain. A value another
document still holds SHALL survive, also when that other document is being
pseudonymised at the same moment.

#### Scenario: A shared value survives

- **WHEN** a document is deleted while another document holds the same token
- **THEN** that token's encrypted value remains and the other document's
  registry row is untouched

#### Scenario: Deleted means unopenable

- **WHEN** a document's keys have been destroyed
- **THEN** no sealed object of the document can be decrypted by the service

#### Scenario: Grants scoped to the document go with it

- **WHEN** a document with a grant scoped to it and an unscoped grant is
  deleted
- **THEN** the scoped grant is gone, the unscoped one remains, and the answer
  reports one grant deleted

### Requirement: Locks are taken in one order, key lifecycle before audit

Every writer of the key service's database SHALL take its locks in one
documented order, in which the key-lifecycle chain is taken before the audit
chain and the audit chain is the last lock of any transaction.

#### Scenario: Two deletes and a seal do not deadlock

- **WHEN** a document deletion, an originals deletion and a seal run against
  each other
- **THEN** all complete and none is aborted by a deadlock

### Requirement: The key service decides a reveal from its own facts

The key service SHALL decide a reveal from its own grants, roles, record of
each document's domain and token registry, and SHALL reveal a token only when
it was requested, is registered for the document in question, is of a type the
caller is authorised for, and its encrypted value and key are present. Nothing
the calling service sends SHALL widen what is revealed.

#### Scenario: Another document's token is not revealed

- **WHEN** a caller covered for document A with type PERSON asks to reveal a
  PERSON token that is registered only for document B
- **THEN** that token is not revealed and the answer does not name it

#### Scenario: Only authorised types

- **WHEN** a caller whose grant allows PERSON asks for PERSON and IBAN
- **THEN** only PERSON tokens are revealed and IBAN is reported as withheld

#### Scenario: The PDF view carries no values

- **WHEN** a reveal is asked with the PDF view
- **THEN** the answer lists the resolved tokens and contains no clear value

### Requirement: The key service verifies the person itself

The key service SHALL verify the person's signed assertion itself (signature,
issuer, its own configured audience, validity window) and SHALL NOT accept an
identity from a header or from the calling service's token. It SHALL accept
assertions from one configured issuer only, SHALL require a verified email as
the person's label, and SHALL always check that the person is the grant's
recipient.

#### Scenario: A forged identity is refused

- **WHEN** a reveal carries a forged, expired, not-yet-valid,
  foreign-audience or other-issuer assertion
- **THEN** the service answers 401, reads no grant, document or mapping, and
  decrypts nothing

#### Scenario: A service token is not a person

- **WHEN** a reveal carries a valid service token and no assertion
- **THEN** it is refused and nothing is decrypted

### Requirement: The grant is decided before any document fact

Both reveal endpoints of the key service SHALL judge the grant on its own
domain before reading anything about the document, and SHALL answer every
caller it does not cover with 403 `{"detail": "grant not applicable"}`, the
same status and body whatever the cause, including an unknown or deleted
document. Deletion SHALL be told only to a covered caller. The service SHALL
never answer 404 or 409 on these endpoints. The decision endpoint SHALL
decrypt nothing and write nothing, and the reveal endpoint SHALL decide again
without relying on an earlier decision.

#### Scenario: A grant that does not apply reads nothing about the document

- **WHEN** a decide or reveal call carries an unknown, revoked, expired or
  other-recipient grant, or a grant for another document
- **THEN** the answer is the uniform refusal and no statement reads the
  service's document, registry, mapping or key tables

#### Scenario: All causes give one answer

- **WHEN** a caller who is not covered asks about an unknown document, a
  document in another domain and a deleted document
- **THEN** every answer has the same status, body and content type

#### Scenario: A grant on a deleted document is refused, not told

- **WHEN** the former recipient of a grant scoped to a document reveals it
  after the document was deleted in the service
- **THEN** the answer is the uniform refusal, not 410

#### Scenario: A document the service has not seen

- **WHEN** a caller whose grant names a document reveals it before the service
  has seen that document
- **THEN** the answer is the uniform refusal

#### Scenario: A grant revoked between the calls

- **WHEN** a grant is revoked after a successful decide and before the reveal
- **THEN** the reveal is refused and nothing is decrypted

### Requirement: A reveal in the key service is audited, a refusal leaves no trace

Every successful reveal SHALL append one record to the service's audit stream
naming the calling service, the person, the grant's recipient, the grant, the
requested, authorised and resolved types and the resolved tokens, with no
clear value. A refused reveal SHALL write no record and SHALL log nothing that
names its cause or the document's existence or state.

#### Scenario: The reveal is on the record

- **WHEN** a reveal succeeds
- **THEN** one audit record holds its tokens and types and no value, the
  answer's resolved types equal the record's, and the chain verifies

#### Scenario: A refusal is silent about its cause

- **WHEN** reveals are refused for an unknown, a deleted and an out-of-scope
  document
- **THEN** the audit stream is unchanged and the captured logs are the same
  for each apart from the document id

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

### Requirement: Maintenance state is derived from the key-lifecycle stream and switched by a command

wordsworth SHALL have a maintenance state, off by default. The state SHALL be
derived from the latest entering or leaving event in the append-only
key-lifecycle stream, which is shared by all replicas and read on every check
without a cache, so every replica sees a change without a restart. A command
SHALL turn the state on, turn it off and report it. Entering and leaving SHALL
be recorded with the actor and without any value, and only when the state
changes. A shared check SHALL refuse with a retryable error that names
maintenance while the state is on. This requirement pauses no write by
itself; the writers that use the check are specified in the requirements
that follow.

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

### Requirement: A paused write is refused over HTTP before its body is read

While maintenance mode is on, every route the route inventory declares as
paused SHALL refuse with status 503, `Retry-After: 60` and a detail naming
maintenance, and nothing SHALL be written. The upload routes `POST /ingest`,
`POST /reprocess` and `POST /datasets/pseudonymize` SHALL be paused. The
refusal SHALL come before the request body is read. A route that declares a
caller-right gate SHALL decide that gate first. A maintenance refusal raised
inside a route SHALL get the same answer. The state SHALL be read on every
check from the key-lifecycle stream, so every replica follows a switch
without a restart. The set of paused routes SHALL be declared in the route
inventory and checked against the registered routes in both directions.

#### Scenario: A paused route refuses in maintenance

- **WHEN** maintenance is on and a caller who passes the route's caller-right
  gate sends a request to a paused route
- **THEN** the answer is 503 with `Retry-After: 60` and a detail naming
  maintenance, and no document, audit, mapping, key, grant, role or
  group-mapping row has changed

#### Scenario: The caller-right gate decides first

- **WHEN** maintenance is on and a caller on no list sends a request to a
  paused upload route
- **THEN** the answer is the caller-right gate's 403

#### Scenario: The refusal comes before an upload is read

- **WHEN** maintenance is on and an `/ingest` upload arrives
- **THEN** the 503 is sent with the body unread

#### Scenario: Every replica follows without a restart

- **WHEN** maintenance is switched on while two replicas run
- **THEN** both refuse a paused route at once, and neither refuses it once
  maintenance is switched off

#### Scenario: A route and the inventory disagree

- **WHEN** a paused route lacks the gate, or an unpaused route has it
- **THEN** the inventory check fails and names the route

### Requirement: Deletion, grant, role and console role writes are paused in maintenance

While maintenance mode is on, `DELETE /documents/{document_id}`,
`DELETE /dossiers/{dossier_id}`, the role and group-role writes
(`POST /roles`, `PUT /roles/{name}/types`, `POST /roles/{name}/deactivate`,
`POST /roles/{name}/activate`, `PUT /group-roles/{group}/{role}`,
`DELETE /group-roles/{group}/{role}`), the grant writes (`POST /grants`,
`POST /grants/{grant_id}/revoke`) and the four console role writes
(`POST /console/roles`, `POST /console/roles/switch`,
`POST /console/group-roles`, `POST /console/group-roles/delete`) SHALL be
paused routes: each SHALL refuse with 503, `Retry-After: 60` and a detail
naming maintenance before its body is read, and nothing SHALL be written. On
these routes the caller's right is checked in the body, so the 503 SHALL come
first. Reads SHALL stay up: searching, the console's pages and reveal SHALL
answer as when maintenance is off.

#### Scenario: A deletion or grant write refuses in maintenance

- **WHEN** maintenance is on and a caller sends a request to one of these
  routes
- **THEN** the answer is 503 with `Retry-After: 60`, before any check of the
  caller's right, and no document, audit, mapping, key, grant, role or
  group-mapping row has changed

#### Scenario: Reads stay up

- **WHEN** maintenance is on and a caller searches, opens a console page or
  reveals
- **THEN** each answers as when maintenance is off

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

### Requirement: wordsworth's key state is copied into the key service complete and verified, or not at all

A copy of wordsworth's key vault, mappings, document keys, token registry and
known documents into the key service's database SHALL be verified before it is
kept: row counts per table, key-vault rows equal, every mapping decrypting to
the same value under the copied keys, every sealed original opening, every
domain equal to its `register` record, and every token in a live document's
current text present in that document's copied registry. Any failed check
SHALL leave the service's copied tables as they were before the copy. The copy
SHALL NOT change which driver wordsworth uses.

#### Scenario: A mismatch leaves nothing behind

- **WHEN** one copied mapping does not decrypt to the same value under the
  service's keys
- **THEN** the copy exits non-zero, names the failed check, and the service's
  copied tables are empty

#### Scenario: An incomplete registry aborts the copy

- **WHEN** a live document's current text holds a token that is not in
  wordsworth's registry for that document
- **THEN** the copy exits non-zero and nothing is kept

#### Scenario: A copy needs maintenance mode and an empty target

- **WHEN** a copy is started while maintenance mode is off, or while one of
  the service's copied tables holds a row
- **THEN** it is refused before anything is read or written

#### Scenario: A rehearsal keeps nothing

- **WHEN** a rehearsal runs and every check passes
- **THEN** it reports the counts and both databases are unchanged

#### Scenario: Nothing switches

- **WHEN** a copy has completed
- **THEN** wordsworth still uses its in-process drivers and
  `WORDSWORTH_KEY_OPERATIONS=service` still refuses to start

### Requirement: The copy never shows a value and records where the window starts

The copy SHALL report counts and check names only, never a clear value, a
token or key material, in its output or its logs. A successful copy SHALL
append a `cutover_copied` event to the key service's key-lifecycle stream and
one to wordsworth's, each naming the other side's head, and the verification
window of the drop SHALL be measured from wordsworth's event.

#### Scenario: A failing run shows no value

- **WHEN** a copy fails a check
- **THEN** its output and logs hold counts and the check's name, and none of
  the values, tokens or keys it compared

#### Scenario: The window event exports and verifies

- **WHEN** a range of wordsworth's key-lifecycle events containing the
  `cutover_copied` event is exported and verified
- **THEN** the verification passes, because no payload field has the name of
  an envelope field

#### Scenario: A completed copy is recorded on both sides

- **WHEN** a copy completes
- **THEN** both key-lifecycle streams hold one `cutover_copied` event and both
  chains verify
