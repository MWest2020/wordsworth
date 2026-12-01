## ADDED Requirements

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
