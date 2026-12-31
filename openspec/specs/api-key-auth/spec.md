# api-key-auth Specification

## Purpose

Knowing which caller is on the other end — optional in general, required where it
counts.

Authentication is optional because wordsworth also runs as an engine inside a
trusted boundary, and demanding keys there buys nothing. But it is not optional
in effect: **the authenticated caller is recorded on reveal.** An identity that
came back out of the system without a name attached to the request is the one
audit gap that cannot be reconstructed afterwards.

## Requirements

### Requirement: Optional per-caller API-key authentication

The API SHALL support optional per-caller authentication via API keys configured
as `label:key` pairs. When no keys are configured, authentication SHALL be off
and every endpoint SHALL remain reachable without credentials (unchanged
behaviour). When keys are configured, every endpoint except the ops probes
(`/health`, `/metrics`) SHALL require a valid `X-API-Key` header; a missing or
unknown key SHALL yield 401. Key values SHALL NOT be logged or returned.

#### Scenario: Open when unconfigured

- **WHEN** no API keys are configured
- **THEN** a request without any key header succeeds as before

#### Scenario: Required when configured

- **WHEN** API keys are configured
- **THEN** a request to a protected endpoint with no or an invalid `X-API-Key`
  is rejected with 401, and a request with a valid key succeeds

#### Scenario: Ops probes stay open

- **WHEN** API keys are configured
- **THEN** `/health` is still reachable without a key

### Requirement: Authenticated caller recorded on reveal

When API-key auth is enabled, a reveal SHALL record the authenticated caller's
label in the deanonymise audit record, in addition to (not replacing) the grant
recipient and grant id, and SHALL NOT record any clear PII.

#### Scenario: Reveal audit names the caller

- **WHEN** an authenticated caller reveals a document through a grant
- **THEN** the `deanonymize` audit record carries the caller's label and the
  grant recipient, and contains no clear PII value

### Requirement: Fetching the issuer's keys must not block startup

Fetching the discovery document or the JWKS SHALL NOT happen during startup, but
on the first request that verifies a token, with a cache. If the fetch fails,
that request SHALL yield no caller and the application SHALL keep running. The
JWKS address MAY be configured separately; the discovery document SHALL then not
be fetched, and the issuer SHALL still be checked against `iss`. Every HTTP call
SHALL send a User-Agent.

#### Scenario: The provider is unreachable

- **GIVEN** a configured issuer that does not answer
- **WHEN** the application starts and a request with a token arrives afterwards
- **THEN** the application runs, that request yields no caller, and the rest of
  the API keeps working

#### Scenario: An internal JWKS address

- **GIVEN** a JWKS address configured on an internal Service
- **WHEN** a token is verified
- **THEN** that address is used, no discovery document is fetched, and the
  issuer is still checked against `iss`

### Requirement: Identity comes from a configurable OIDC issuer

The API SHALL be able to establish the caller from a signed OIDC token of a
configured issuer, checking the signature, the issuer, the audience and the
expiry. Cloudflare Access SHALL remain one possible filling-in of that
configuration. The token SHALL be read from `Authorization: Bearer …` or from
`cf-access-jwt-assertion`; an email address from a header SHALL never be
trusted. Without a valid token and without a valid API key there SHALL be no
caller.

Issuer and audience are both required before an OIDC verifier exists at all: a
JWKS address on its own is the *address* of the keys, not the decision to use
them.

#### Scenario: A valid Keycloak token

- **GIVEN** an issuer `https://iam.westerweel.work/realms/westerweel` and
  audience `wordsworth`
- **WHEN** a request arrives with a valid token from that issuer
- **THEN** the caller is the verified email address from the token

#### Scenario: A token from another issuer

- **GIVEN** the same configuration
- **WHEN** the token comes from another issuer, names another audience, or has
  expired
- **THEN** there is no caller, and the request may not issue a grant or read
  full text

#### Scenario: Only an email header

- **WHEN** a request sends only an email address in a header, without a signed
  token
- **THEN** there is no caller

### Requirement: Corpus read is required wherever the corpus is returned or changed

Where a corpus-read list is configured, every route that returns corpus content
or corpus metadata SHALL require the caller to be on that list, and SHALL
answer 403 to any other caller, also when that caller is authenticated. Corpus
metadata is what says which documents exist, their state, what they are about,
which PII types they carry, and who was granted what on them. This SHALL hold
for the API and for the console alike: search, hybrid search, question
answering, both exports, a document's text, redacted PDF, metadata and state,
a dossier's topics and summaries, and the declared combinations.

One route is carved out. The redacted PDF, `GET /documents/{id}/redacted.pdf`,
is decided by `document-read`: the caller is on the corpus-read list, or holds
a grant that is in force on that document (capability `grants`, "A document
grant lets its recipient read that document"). Any other caller SHALL get the
same 403 as for any corpus-read route. No other route in this requirement is
carved out.

A route that changes what a reader sees of the corpus SHALL require the same:
recording detection feedback on a document, computing or renaming topics,
labelling a topic, computing summaries, re-de-identifying documents
(`POST /reprocess`), and adding documents (`POST /ingest`), which creates
documents and dossiers and puts documents into dossiers that readers search.
A refused write SHALL leave no trace: no audit record, no changed row, no
stored object.

Where the corpus-read list is empty the scope is off and behaviour SHALL be
unchanged. Where no caller authentication is configured behaviour SHALL be
unchanged. A caller on the list SHALL get the answers he got before.

#### Scenario: A caller on no list is refused on every reading route

- **WHEN** a corpus-read list is configured and an authenticated caller who is
  not on it, and holds no grant in force on the document, requests
  `GET /search`, `GET /hybrid`, `GET /ask`,
  `GET /export/ranking.csv`, `GET /export/anonymized.zip`,
  `GET /documents/{id}`, `GET /documents/{id}/state`,
  `GET /documents/{id}/anonymized`, `GET /documents/{id}/redacted.pdf` or
  `GET /dossiers/{id}/topics`
- **THEN** each answers 403

#### Scenario: A caller on no list cannot change what readers see

- **WHEN** that caller sends `POST /documents/{id}/feedback`,
  `POST /dossiers/{id}/topics`, `PATCH /topics/{id}`,
  `POST /topics/{id}/label`, `POST /dossiers/{id}/summaries` or
  `POST /reprocess`, with or without a list of document ids
- **THEN** each answers 403, no audit record, topic or summary was written or
  changed, and no document was re-de-identified

#### Scenario: A caller on no list cannot add documents

- **WHEN** a corpus-read list is configured and an authenticated caller who is
  not on it, a grant issuer who is no reader included, uploads a PDF to
  `POST /ingest`, into a new dossier or an existing one
- **THEN** the answer is 403, and no document, dossier, dossier membership,
  audit record or stored object was written

#### Scenario: A reader is unaffected

- **WHEN** a caller on the corpus-read list requests the same routes
- **THEN** each answers as it did before this requirement

#### Scenario: The key the thin client and an orchestrator use still works

- **WHEN** a caller whose label is on the corpus-read list, as the `cli` and
  `console` labels are, searches, exports, reads a document's state, starts
  a reprocess run and uploads a document to `POST /ingest`
- **THEN** every one of those requests is answered as before

#### Scenario: An empty list changes nothing

- **WHEN** no corpus-read list is configured
- **THEN** every authenticated caller gets the answers he got before, an
  upload to `POST /ingest` included

### Requirement: A corpus-read refusal comes before the lookup

A caller without corpus read SHALL be refused before the route looks anything
up or validates the path and the query, so that the answer is the same 403 for
an id that exists and one that does not, and for a complete and an incomplete
request. This SHALL hold for the request body too: a body that is malformed
is answered 403 to that caller like any other, because it is not read.

#### Scenario: An unknown document is refused, not reported

- **WHEN** a caller who is not on the corpus-read list requests
  `GET /documents/{id}/state` or `GET /documents/{id}`, or sends
  `POST /documents/{id}/feedback`, for an id that does not exist
- **THEN** the answer is 403 and not 404, with the same body as for an id that
  exists

#### Scenario: A missing parameter is refused, not explained

- **WHEN** that caller requests `GET /search` without a query or a dossier
- **THEN** the answer is 403

#### Scenario: A malformed body says nothing about the corpus

- **WHEN** that caller sends `PATCH /topics/{id}` with a body that is not JSON,
  for an id that exists and for one that does not
- **THEN** both answer 403 with the same body, and nothing is changed

#### Scenario: A reader still hears what is wrong

- **WHEN** a caller on the corpus-read list sends the same request
- **THEN** the answer is 422

### Requirement: Every route has a recorded access decision

Every route the application mounts SHALL be recorded in one inventory with the
check it applies and the reason: corpus read, document read, grant read, grant
issue, delete, decided by a grant, any authenticated caller, or open. The
closed vocabulary of policies includes `document-read`, which a route
declares as a gate of that name.

The test suite SHALL fail when a mounted route is missing from the inventory,
when an inventory entry names a route that is not mounted, when an API route
recorded as corpus read or document read does not declare that check, and when
a route does not refuse a caller its entry says it refuses. A route recorded as
document read refuses a caller on no list who holds no grant in force on the
document. So that no route escapes the
comparison, the suite SHALL also fail when the application under test was
built without one of its optional backends, when a container of routes (an
included router or a mounted application) was not descended into, when a route
object of a kind the comparison does not know is present, and when a WebSocket
route is present, since those are not authenticated. `HEAD` SHALL be treated as
the `GET` of the same route.

A route that writes (any method other than `GET` and `HEAD`) SHALL be recorded
behind a check that refuses a caller on no list, or as decided by a grant. The
suite SHALL fail for a writing route recorded as any authenticated caller or
as open, unless it is named, with its reason, among the open writes; the only
open write is the console's login form.

Routes that need no corpus read SHALL be exactly those the inventory records
as such, each with its reason:

- without any key: the liveness probe, the metrics endpoint, the login page
  and the console's static assets;
- for any authenticated caller: logout, the root redirect, the API schema and
  the console page `/console/gedeeld`, which lists only the caller's own
  shares and carries no gate;
- behind another check: the routes that issue, revoke and inspect grants and
  manage roles, `POST /datasets/pseudonymize` (grant issue), the two delete
  routes (delete), and the two reveal routes (the grant itself);
- decided by `document-read`: `GET /documents/{id}/redacted.pdf` and the
  console document page `GET /console/documents/{id}`.

#### Scenario: A new route without a decision fails the suite

- **WHEN** a route is added to the application and not to the inventory
- **THEN** the test suite fails and names the route

#### Scenario: A route that loses its check fails the suite

- **WHEN** the corpus-read check is removed from a route the inventory records
  as corpus read
- **THEN** the test suite fails

#### Scenario: A route recorded as document read that loses its gate fails the suite

- **WHEN** the `document-read` gate is removed from
  `GET /documents/{id}/redacted.pdf`, or replaced by the corpus-read gate
- **THEN** the test suite fails and names the route

#### Scenario: A writing route without a check fails the suite

- **WHEN** a route that writes is recorded in the inventory as open to any
  authenticated caller, and is not the console's login form
- **THEN** the test suite fails and names the route

#### Scenario: A backend the test does not mount fails the suite

- **WHEN** the application gains an optional backend that mounts routes, and
  the test's application is built without it
- **THEN** the test suite fails and names the parameter

#### Scenario: A WebSocket route fails the suite

- **WHEN** a WebSocket route is added to the application
- **THEN** the test suite fails

#### Scenario: The probes stay open

- **WHEN** authentication and a corpus-read list are configured
- **THEN** `GET /health` and `GET /metrics` answer without a key, and the login
  page answers without a key

### Requirement: A dataset run requires the grant-issue right

When caller authentication is on, `POST /datasets/pseudonymize` SHALL answer
only a caller who may issue grants, and SHALL answer 403 to any other caller,
corpus readers included, before the upload is processed. A dataset run returns
the token of every value it is given, made with the same keys and in the same
domain as the tokens in documents; a caller who can see tokens could use it to
confirm which value a token stands for, which is what a grant is for. A
refused run SHALL leave no document row, no audit record and no mapping.

Without caller authentication behaviour SHALL be unchanged.

#### Scenario: A reader who is no issuer cannot look a value up

- **WHEN** a caller on the corpus-read list who is not an issuer, or a caller
  on no list, uploads a CSV with a column of names to
  `POST /datasets/pseudonymize`
- **THEN** the answer is 403, no token is returned, and no document row, audit
  record or mapping was written

#### Scenario: An issuer runs a dataset as before

- **WHEN** an issuer uploads the same CSV
- **THEN** the answer is 200 with the pseudonymised CSV, as before

### Requirement: An unverified address is not an identity

When the caller is established from an OIDC token, the token SHALL carry
`email_verified` with the value `true`; a token where it is absent, false or
of another type SHALL yield no caller, as a token with a wrong signature does.
The read list and the grants name callers by address, so an address nobody
verified must not be one. An assertion from Cloudflare Access, which carries
no such claim and establishes the address itself, SHALL be accepted as before.
A caller who also presents a valid key SHALL still be that key's caller.

#### Scenario: An unverified address names nobody

- **WHEN** a correctly signed OIDC token for the configured issuer and
  audience carries the address of a caller on the corpus-read list and
  `email_verified` false, or no `email_verified` at all
- **THEN** the request has no caller: 401 for a program, the login page for a
  browser

#### Scenario: A verified address is the caller

- **WHEN** the same token carries `email_verified` true
- **THEN** the caller is that address

### Requirement: An empty read list is said out loud

When caller authentication is on, a grant store is configured and the
corpus-read list is empty, the application SHALL log a warning at startup that
the corpus-read scope is off and every authenticated caller reads the corpus.
It SHALL still start, and SHALL answer as before.

#### Scenario: Authentication and grants without a read list

- **WHEN** the application starts with API keys or an identity provider, a
  grant store, and no corpus-read list
- **THEN** one warning naming the empty list is logged, and requests are
  answered as before

#### Scenario: A configured list is silent

- **WHEN** the application starts with a corpus-read list
- **THEN** no such warning is logged

### Requirement: An upload is refused before it is read

A caller who is refused for who he is, by corpus read, by the grant-issue right
or by the delete right, SHALL be refused before the request body is read or
parsed, on every writing route of the API and the console, so that what a
refused caller sends is not received into memory, spooled, validated or
processed. This covers uploads (`POST /ingest`, `POST /datasets/pseudonymize`),
JSON bodies and console forms alike. A missing or unknown key SHALL still be
answered 401, as before.

Three writing routes are decided by what the body holds, and SHALL be the only
ones that read it first: the console's login form, whose body is the key, and
the two reveal routes, whose body names the grant.

The test suite SHALL fail when a writing route the inventory records as
refusing a caller reads the body of a caller it refuses.

#### Scenario: The upload of a refused caller is not read

- **WHEN** an authenticated caller who is not on the corpus-read list sends a
  multipart upload to `POST /ingest`
- **THEN** the answer is 403 and the request body was not parsed

#### Scenario: No key is still 401

- **WHEN** authentication is configured and a request to `POST /ingest`
  carries no key and no verified identity
- **THEN** the answer is 401, as before

#### Scenario: A refused dataset is not read

- **WHEN** an authenticated caller who may not issue grants, a corpus reader
  included, sends a CSV to `POST /datasets/pseudonymize`
- **THEN** the answer is 403 and no part of the request body was read

#### Scenario: A refused form or JSON body is not read

- **WHEN** an authenticated caller on no list sends a multipart body or a
  malformed JSON body to any other writing route that refuses him, such as
  `POST /console/topics`, `POST /console/roles`, `POST /grants` or
  `PUT /roles/{name}/types`
- **THEN** the answer is 403 and no part of the request body was read

#### Scenario: A new writing route that reads first fails the suite

- **WHEN** a writing route is added whose gate is checked after the body is
  parsed, and it is recorded in the inventory
- **THEN** the test suite fails and names the route

### Requirement: A key label and an address never name the same caller

A caller from an API key is named by the key's label and a caller from a signed
assertion by its address, and both are matched against the same label lists and
grant recipients. The two kinds SHALL NOT be able to bear the same name.

An assertion SHALL name a caller only when its `email` claim has the shape of
an address: one `@` with a non-empty part on both sides, and no whitespace,
control character or comma. Any other value SHALL yield no caller and no
groups, as a wrong signature does, for every kind of issuer. A caller who also
presents a valid key SHALL still be that key's caller.

Where an identity provider is configured, the application SHALL refuse to start
when a configured key label has the shape of an address, and SHALL name the
label and never the key. Where none is configured, key labels SHALL be accepted
as before.

#### Scenario: A token that names a key label is nobody

- **WHEN** a correctly signed, verified token for this application carries the
  `email` claim `console`, and `console` is a key label on the corpus-read list
  and the issuer list
- **THEN** the request has no caller: 401 for a program, the login page for a
  browser

#### Scenario: A person on the list is unaffected

- **WHEN** the same token carries an address that is on the list
- **THEN** the caller is that address and is answered as before

#### Scenario: A key labelled as an address beside a provider

- **WHEN** the application starts with an identity provider and a key labelled
  `mark@westerweel.work`
- **THEN** it refuses to start with an error that names the label and not the
  key

#### Scenario: A key labelled as an address without a provider

- **WHEN** the application starts with that key and no identity provider
- **THEN** it starts, and the key's caller is that label
