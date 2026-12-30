## MODIFIED Requirements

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
