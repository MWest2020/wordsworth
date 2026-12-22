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
