## ADDED Requirements

### Requirement: The share service issues one grant per live document

The system SHALL provide a function that issues a share: one document-scoped
grant per live document of a document, a topic or a dossier, for one recipient,
at a privacy protection level or a role, with an expiry. Each grant SHALL be
issued by the function `POST /grants` uses and SHALL write its own issue event
to the key-lifecycle audit stream. The grants of one share SHALL carry one
share id and SHALL be issued in one transaction: all of them, with their
events, or none. A grant issued any other way SHALL carry no share id.

A share SHALL always have an expiry. It SHALL NOT issue a grant without a
document scope, SHALL NOT name the beheerder role, and SHALL NOT name a role
that does not exist or is switched off. It SHALL only narrow what
`POST /grants` allows. Each grant SHALL be issued on its document's own domain.

A live document is one the console does not hide: not deleted and not a
superseded copy. A share is the documents it was issued for at that moment; a
document that joins the dossier or the topic later SHALL NOT become part of
it. A dossier of any size SHALL be shared whole.

Every refusal SHALL come before the first write. A message of the service SHALL
NOT contain a PII value from a document, including its original filename; it
SHALL name a document by the word "document" and the first eight characters of
its content hash, as `shared_documents.neutral_label(doc)` gives it. This
holds for every refusal, including the refusal of a document scope whose
document is unknown or has none live: no message SHALL carry a raw UUID.

#### Scenario: A refusal names a document without its UUID

- **WHEN** a share is requested for a document scope that is refused
- **THEN** the message names the document as `document <hash8>`, and neither
  the document's UUID nor its filename appears in it

#### Scenario: A dossier is shared

- **WHEN** a share is issued for a dossier of three live documents, one deleted
  document and one superseded copy, to a recipient at PPL 1
- **THEN** three grants exist, one per live document, with the same share id,
  the recipient and the PPL 1 types, and the audit stream gained three issue
  events

#### Scenario: A large dossier is shared whole

- **WHEN** a share is issued for a dossier of 201 live documents
- **THEN** 201 grants exist

#### Scenario: A share that fails halfway issues nothing

- **WHEN** issuing the third of five grants of a share fails
- **THEN** none of the five grants exists and the audit stream holds no event
  of that share

#### Scenario: A share cannot appoint a beheerder

- **WHEN** a share is asked at the role `beheerder`
- **THEN** it is refused before any grant is issued

#### Scenario: A role that is switched off cannot be shared at

- **WHEN** a share is asked at a role that is switched off
- **THEN** it is refused with a message that names the role and says it is
  switched off, no grant exists and the audit stream gained no event

#### Scenario: An invalid request issues nothing

- **WHEN** a share is asked with an empty recipient, with both or neither of a
  level and a role, with a level above 3, with an unknown role, with no expiry,
  an expiry without a timezone or an expiry in the past, for an unknown
  document, topic or dossier, or for a scope with no live document
- **THEN** it is refused, no grant exists and the audit stream gained no event

#### Scenario: A filename does not appear

- **WHEN** a share of a document whose filename holds a person's name is
  refused
- **THEN** the message names the document by its hash and does not contain the
  filename

#### Scenario: A later document is not shared

- **WHEN** a document is added to a dossier after the dossier was shared
- **THEN** no grant exists for the recipient on that document

#### Scenario: An API grant has no share

- **WHEN** a grant is issued through `POST /grants`
- **THEN** it carries no share id

### Requirement: The share service reads a topic's members from the index or shares nothing

The members of a topic SHALL be read from the search index, where topic
membership lives, and only members that are live documents of the topic's
dossier SHALL get a grant. When the index cannot be reached, sharing a topic
SHALL fail with that error, and no grant and no audit event SHALL come into
being. When the index returns as many entries as the read's limit, so that more
may exist, the share SHALL be refused. Sharing a document or a dossier SHALL
NOT depend on the index.

#### Scenario: A topic is shared

- **WHEN** a topic whose index membership holds two live documents and a stale
  entry for a deleted one is shared
- **THEN** two grants are issued

#### Scenario: The index is unreachable

- **WHEN** a topic is shared while the index cannot be reached
- **THEN** the call fails, no grant exists and the audit stream gained no event

#### Scenario: A membership that may be cut off is refused

- **WHEN** the index returns as many entries for the topic's dossier as the
  read's limit
- **THEN** the share is refused with a message that says so, and no grant is
  issued

#### Scenario: A dossier is shared while the index is unreachable

- **WHEN** a dossier is shared while the index cannot be reached
- **THEN** the share is issued as usual

### Requirement: The share service revokes a share as a whole

Revoking a share SHALL revoke every grant of that share that is still active,
each through the function that revokes a single grant and each with its own
revoke event naming the caller as actor, in the caller's one transaction.
Revoking a share again SHALL change nothing and write no event. A grant of
another share, or of no share, SHALL NOT be touched. An unknown share SHALL be
reported as not found. Two revokes of one share at the same moment SHALL
together write exactly one revoke event per grant. Deleting a document of a
share SHALL need no change to the share.

#### Scenario: A share is revoked

- **WHEN** a share of three grants is revoked
- **THEN** all three are revoked, the audit stream gained three revoke events,
  and a grant issued to the same recipient outside that share is still active

#### Scenario: Revoking twice writes nothing

- **WHEN** the same share is revoked a second time
- **THEN** no grant changes and the audit stream gained no event

#### Scenario: Two revokes at once

- **WHEN** two revokes of the same share of three grants run at the same moment
- **THEN** the three grants are revoked and the audit stream gained three
  revoke events, not six

#### Scenario: An unknown share

- **WHEN** a share id that no grant carries is revoked
- **THEN** the call reports it as not found and writes nothing

#### Scenario: A document of the share is deleted

- **WHEN** one document of a share is deleted and the share is then revoked
- **THEN** the remaining grants of the share are revoked
