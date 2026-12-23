# grants Specification

## Purpose

Who may reveal what, for how long: per-type grants, revocable and expiring.

Reveal capability is the sharpest thing this system has, so it is not a role or a
flag — it is a grant: scoped to types (or to a PPL level), with an expiry, and
revocable.

**Revocation and expiry withhold authorisation** at use time, not at issue time.
A grant that keeps working until something is cleaned up is a permission you
cannot actually take back. And issuing and revoking are **audited without key
material**, which is the rule this whole repository keeps returning to: the
record proves what happened without becoming a second copy of the secret.

## Requirements

### Requirement: Per-type reveal grants

The system SHALL represent authorization to reveal PII as a grant naming a
recipient and a set of PII types, optionally scoped to a single document and/or an
expiry. A grant SHALL carry no key material and no clear PII. Grants SHALL be
issued and revoked; revocation SHALL be idempotent.

A grant without a document scope ("global") SHALL authorize any document ONLY
where the deployment explicitly allows global grants. Where it does not — the
default — such a grant SHALL authorize nothing, whenever and however it was
issued, and SHALL be refused at issue.

#### Scenario: A grant authorizes only its own types

- **WHEN** a grant for types {PERSON} is asked to authorize a reveal of
  {PERSON, BSN}
- **THEN** it authorizes exactly {PERSON}

#### Scenario: A scoped grant applies only to its own document

- **WHEN** a grant scoped to document D authorizes a reveal
- **THEN** it authorizes for D and authorizes nothing for another document,
  whether or not the deployment allows global grants

#### Scenario: An unscoped grant is inert unless global grants are allowed

- **WHEN** a grant with no document scope is asked to authorize a reveal of its
  allowed types
- **THEN** it authorizes the empty set where the deployment does not allow global
  grants, and its allowed types where it does

### Requirement: Revocation and expiry withhold authorization

A revoked grant SHALL authorize nothing. A grant past its expiry SHALL authorize
nothing. Authorization SHALL be a pure decision returning the permitted subset of
the requested types (empty when denied), never raising for the denied case.

#### Scenario: Revoked grant authorizes nothing

- **WHEN** a grant is revoked and then asked to authorize its previously allowed
  type
- **THEN** it authorizes the empty set

#### Scenario: Expired grant authorizes nothing

- **WHEN** the current time is at or past a grant's expiry
- **THEN** it authorizes the empty set, while before the expiry it authorizes its
  allowed types

### Requirement: Grant issue and revoke are audited without key material

Issuing and revoking a grant SHALL each append an event to the append-only
key-lifecycle audit stream (not the document hash-chain), recording the grant id,
recipient, allowed types, and actor. No key material SHALL ever be written.

#### Scenario: Issue and revoke each write one audit event

- **WHEN** a grant is issued and later revoked
- **THEN** the key-lifecycle stream gains one issue event and one revoke event
  naming the grant and actor, and no key material appears in the stream

### Requirement: Grant admin over HTTP

De API SHALL een operator laten uitgeven, inspecteren en intrekken van
reveal-grants over HTTP, gemount alleen wanneer een grant-store geconfigureerd is.
Uitgeven en intrekken SHALL beperkt zijn tot callers die de deployment expliciet
als uitgever aanwijst wanneer caller-authenticatie aanstaat; een caller buiten die
kring SHALL 403 krijgen, ook als hij verder geauthenticeerd is. Staat er geen
caller-authenticatie aan, dan is er geen caller om op te beslissen en blijft het
gedrag ongewijzigd. Een lege uitgeverskring SHALL met authenticatie aan **niemand**
toestaan — een grant is de sleutel tot klare PII en dat recht hoort een expliciete
keuze te zijn, geen restwaarde.

Uitgeven SHALL een recipient, een lijst PII-types, een optionele documentscope en
een optionele tijdzone-bewuste expiry accepteren (een naïeve of ongeldige expiry,
of een ongeldig document-id, SHALL met 400 geweigerd worden). Uitgeven met een
documentscope die naar een onbekend document wijst SHALL met 404 geweigerd
worden, vóór enige write — dezelfde weigering als de andere document-routes
geven, en niet een databasefout die als 500 naar buiten komt. Uitgeven zonder
documentscope SHALL met 400 geweigerd worden waar de deployment geen globale
grants toestaat. Intrekken van een onbekende grant SHALL 404 geven; intrekken
SHALL idempotent zijn. Elke uitgifte en intrekking SHALL in de
key-lifecycle-audit terechtkomen. Geen antwoord SHALL sleutelmateriaal of klare
PII bevatten.

Inspecting a grant (`GET /grants/{id}`) SHALL, when caller authentication is
on, answer only a caller who may read the corpus or who may issue grants. Any
other caller SHALL get 403 before the grant is looked up, so that the answer
does not say whether the grant exists. Being the recipient of a grant SHALL
NOT by itself admit a caller to inspect it. An admitted caller SHALL get 404
for an unknown grant. Where no corpus-read list is configured, inspecting
SHALL behave as before.

#### Scenario: Een geauthenticeerde caller buiten de uitgeverskring mint niets

- **WHEN** caller-authenticatie aanstaat en een caller die niet als uitgever is
  aangewezen een grant probeert uit te geven of in te trekken
- **THEN** wordt het geweigerd met 403 en ontstaat er geen grant en geen
  audit-event

#### Scenario: Vergeten kring betekent niemand

- **WHEN** caller-authenticatie aanstaat maar er is geen uitgeverskring
  geconfigureerd
- **THEN** kan niemand een grant uitgeven of intrekken

#### Scenario: Zonder authenticatie ongewijzigd

- **WHEN** er geen caller-authenticatie is geconfigureerd
- **THEN** gedraagt de grant-admin zich als voorheen

#### Scenario: Onbekend document

- **WHEN** een uitgever een grant aanvraagt met een goed gevormd `document_id`
  dat niet bestaat
- **THEN** antwoordt de API met 404 "unknown document" en ontstaat er geen
  grant en geen audit-event

#### Scenario: A caller on no list cannot inspect a grant

- **WHEN** an authenticated caller who is neither on the corpus-read list nor
  an issuer requests `GET /grants/{id}` for an existing grant and for an
  unknown id
- **THEN** both answer 403 with the same body

#### Scenario: An issuer and a reader can inspect

- **WHEN** an issuer, or a caller on the corpus-read list, requests
  `GET /grants/{id}` for an existing grant
- **THEN** the answer is 200 with the grant, and 404 for an unknown id

### Requirement: Grants may be issued by PPL level

`POST /grants` SHALL accept `ppl` (integer 0–3) as an alternative to
`allowed_types`. The server SHALL expand `ppl` via the PII category registry and
persist the result as `allowed_types`; the stored grant model is unchanged.
Supplying both or neither SHALL be rejected with 422.

#### Scenario: PPL shorthand is expanded on issue

- **WHEN** a grant is issued with `ppl: 1`
- **THEN** the stored `allowed_types` equals the registry's PPL 1 set and the
  response reports `ppl: 1`

#### Scenario: Both forms at once are rejected

- **WHEN** a grant request carries both `ppl` and `allowed_types`
- **THEN** the API responds 422 and no grant is created

### Requirement: A document grant lets its recipient read that document

The recipient of a grant that is active, not expired and scoped to one document
SHALL be allowed to open the redacted PDF and the console page of that document
without being on the corpus-read list. The grant SHALL open nothing else: no
other document, no search, no list of documents, no dossier, no topic, no
export, and not the de-identified text over the API.

The recipient SHALL be matched by the rule a reveal uses, and by that one
implementation of it: the caller's label equals the grant's recipient exactly,
ignoring only surrounding whitespace. The types a grant allows SHALL NOT matter: a grant at PPL 0 counts.

The decision SHALL be made in one place, used by the redacted-PDF route and by
the console document page. Every refusal SHALL be a 403 with the message the
corpus-read refusal gives today, so that an answer does not tell a caller
whether the document exists, was shared with somebody else, or was shared with
him and taken back.

A caller on the corpus-read list SHALL be unaffected, and where the corpus-read
list is empty (the scope is off) behaviour SHALL be unchanged.

#### Scenario: The recipient opens a shared document

- **WHEN** an issuer grants a caller who is not on the corpus-read list a
  document-scoped grant at PPL 0 on document D, and that caller requests the
  redacted PDF of D and the console page of D
- **THEN** both answer 200

#### Scenario: A document that was not shared is refused

- **WHEN** that caller requests the redacted PDF or the console page of another
  document in the same dossier
- **THEN** the answer is 403

#### Scenario: A third caller is refused

- **WHEN** a caller who is neither on the corpus-read list nor the recipient
  requests the redacted PDF or the console page of D
- **THEN** the answer is 403

#### Scenario: A revoked grant is refused

- **WHEN** the grant on D is revoked and its recipient requests D again
- **THEN** the answer is 403, on the next request

#### Scenario: An expired grant is refused

- **WHEN** the current time is at or past the grant's expiry
- **THEN** the recipient's request for D answers 403, while one second before
  the expiry it answered 200

#### Scenario: A grant without a document scope is not a share

- **WHEN** a caller who is not on the corpus-read list holds an active grant
  with no document scope, in a deployment that allows global grants, or on the
  name of the beheerder role
- **THEN** his request for any document's redacted PDF or console page answers
  403

#### Scenario: A grant issued again after a revoke opens the document again

- **WHEN** the grant on D is revoked and the issuer then issues the same
  recipient a new grant on D
- **THEN** the recipient's request for D answers 200, on the strength of the
  new grant, while the revoked one stays revoked

#### Scenario: Surrounding whitespace is not a different name

- **WHEN** a grant's stored recipient differs from the caller's label only by
  surrounding whitespace
- **THEN** the caller is the recipient and his request for D answers 200, as a
  reveal with that grant would be allowed

#### Scenario: A similar label is not the recipient

- **WHEN** a caller whose label differs from the recipient only in case, or
  only by a prefix, requests D
- **THEN** the answer is 403

#### Scenario: Console search and the other corpus pages stay closed

- **WHEN** the recipient of a grant on D requests `/console/search`,
  `/console`, `/console/documents`, `/console/dossier`, `/console/topics`,
  `/console/feedback`, `GET /documents/{D}/anonymized` or
  `/export/anonymized.zip`
- **THEN** each answers 403

#### Scenario: An unknown document is refused, not reported

- **WHEN** a caller who is not on the corpus-read list requests the redacted
  PDF of a document id that does not exist
- **THEN** the answer is 403 and not 404, as it is today

#### Scenario: A reader on the list is unaffected

- **WHEN** a caller on the corpus-read list requests a document, with or
  without a grant on it
- **THEN** he gets the answer he got before this change, including 404 from
  `GET /documents/{id}/redacted.pdf` for an unknown document

### Requirement: Only a grant that is in force on a live document counts as a share

A grant SHALL count as a share only while its document is live: a document
whose state is `deleted`, or a superseded copy, SHALL NOT be opened through a
grant, by the one rule the console uses to hide documents. A grant that names a
role SHALL count only while that role exists and is switched on, so that
switching a role off takes the reading away at once, as it takes the revealing
away.

The pseudonymisation domain of a grant SHALL NOT be part of this decision.

#### Scenario: A superseded copy is refused

- **WHEN** a caller holds an active grant on a document that has been
  superseded
- **THEN** his request for that document answers 403

#### Scenario: A deleted document is refused

- **WHEN** a shared document is deleted
- **THEN** the recipient's next request for it answers 403

#### Scenario: A role that is switched off takes the reading away

- **WHEN** a recipient holds a document-scoped grant naming a role, and that
  role is switched off
- **THEN** his request for the document answers 403, and 200 again after the
  role is switched back on, without any grant having changed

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

### Requirement: The console shares through the issuer gate with the least defaults

The console SHALL offer "Delen" on a document, a topic and a dossier page, and
SHALL issue a share only through the share service (`shares.share`, the
requirement "The share service issues one grant per live document"). Who may
share from the console SHALL be decided by the issuer gate of `POST /grants`
and by nothing else: with caller authentication on, the labels the deployment
names as issuers. No role, the beheerder role included, SHALL give the right
to share. A refused caller SHALL get 403, and no grant and no audit event SHALL
come into being. "Delen" SHALL be shown only to a caller that gate admits.

The share form SHALL default the level to PPL 0 and the expiry to 30 days from
the moment of sharing, and SHALL NOT offer "no expiry".

No page of the console's sharing (the form, the result page, the list of
shares, a refusal) SHALL contain a PII value from a document, including its
original filename: a document SHALL be named "document" and the first eight
characters of its content hash, for every caller.

#### Scenario: The defaults are the least

- **WHEN** an issuer posts the share form for a document with only a recipient
- **THEN** the grant allows no types and expires 30 days later

#### Scenario: A caller who is not an issuer is refused

- **WHEN** a logged-in caller who is not an issuer label opens the share form,
  posts it, opens the list or a share, or revokes a share, whether or not he
  may read the corpus and whether or not he holds the beheerder role
- **THEN** the answer is 403, no grant changes and the audit stream gains no
  event

#### Scenario: The result page opens for the recipient

- **WHEN** an issuer shares a dossier and the recipient, who is on no read
  list, requests each document link of the result page
- **THEN** each answers 200, and after the share is revoked each answers 403

#### Scenario: A filename does not appear

- **WHEN** an issuer shares a document whose filename holds a person's name
- **THEN** the form, the result page, the list of shares and any refusal name
  the document by its hash and none of them contains the filename
