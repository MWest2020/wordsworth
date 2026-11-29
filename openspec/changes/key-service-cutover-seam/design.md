# Design

Every point a builder would otherwise have to guess is decided here. Where
odin's decisions on #564 settled a point, the section says so. "Chosen in this
amend" marks a point neither the architect nor odin settled; the choice is the
one most consistent with ADR-0009 and the switch and drop changes.

## The shared interface is operations, not `KeyProvider` / `MappingStore`

`KeyProvider.key(key_id) -> Key(material)` and `MappingStore.get(token)` hand
key material and ciphertext to the caller. A service driver cannot implement
them: it must never return either (`key-service-pseudonymise`, "Only reveal
returns a clear value"). So neither is the shared interface. They stay what
the in-process driver uses internally.

Rejected: widening `KeyProvider` and `MappingStore` with service methods (a
driver that raises on half its interface is a fallback in disguise); one
interface that includes reveal now (it pulls #524 into the seam).

## The interface

Module `src/wordsworth/key_operations.py` (the Protocol, the value types, the
exceptions, `OPEN_PURPOSES`):

```python
@dataclass(frozen=True)
class Item:
    type: str
    value: str

@dataclass(frozen=True)
class DeletionResult:
    keys: int       # data keys destroyed
    tokens: int     # registry rows removed for the document
    mappings: int   # mapping rows removed (no other document linked)
    grants: int     # grants scoped to the document removed

class KeyOperations(Protocol):
    def pseudonymise(self, document_id: UUID, domain: str,
                     items: Sequence[Item]) -> list[str]: ...
    def open_original(self, document_id: UUID, object_key: str,
                      purpose: str) -> bytes: ...
    def delete_document(self, document_id: UUID) -> DeletionResult: ...

KeyOperationsFactory = Callable[[Session], KeyOperations]
```

- **`pseudonymise`** returns one token per item, in item order. The four
  `DeletionResult` fields are the four fields of the service's
  `DocumentDeletionResponse` (`keyservice/api_documents.py`).
- **`open_original` keys on the object, not only the document.** A document
  can have more than one object (its original and a recovered scan), and the
  service finds the key row by `object_key` and refuses if the row belongs to
  another document (`keyservice/api_open.py`). So the operation takes both.
- **wordsworth reads the sealed bytes from object storage, in both drivers.**
  The key service holds no S3 credentials (`key-service-originals`), and its
  open route takes the sealed bytes in the request body. The service driver
  reads them with `objects.get_raw(object_key)` and posts them. The in-process
  driver reads them through `OriginalsStore.get_original`. A missing object
  raises `ObjectMissingError` from the object store, unchanged, in both
  drivers.
- **Purpose comes from the caller, from a fixed list.**
  `key_operations.OPEN_PURPOSES` is the same frozenset as
  `keyservice.api_open.PURPOSES` (`process`, `reanonymize`, `ocr_recovery`,
  `redacted_pdf`, `reveal_pdf`, `seal_verify`). It is defined again on
  wordsworth's side rather than imported, because importing the service's route
  module would load the service's settings into wordsworth. A test asserts the
  two sets are equal. Both drivers refuse a purpose outside the list with
  `InvalidPurpose` before they read or send anything. The in-process driver
  records no purpose: today's in-process opens are not audited, and this
  change adds no audit to them.
- **`delete_document`** removes the document's key state only: its data keys,
  its registry rows, every mapping no other document is linked to, and its
  scoped grants. Removing the object, text, index entry and renders, and
  writing the `deleted` transition, stay with `deletion.delete_document`, the
  caller. That matches what `DELETE /v1/documents/{id}` does on the service
  side.
- **Seal is not in the interface** (chosen in this amend). The interface keeps
  the three operations the change was proposed with. The write path
  (`originals_io.write_original`) moves to the service in the switch, which
  adds a seal operation to the interface when it rewires ingest. Adding it here
  would grow this build without anything calling it.

Reveal (`decide`, `reveal`) is not in the interface. Its switch waits for #524.

## The in-process driver

`src/wordsworth/key_operations_inprocess.py`:
`InProcessKeyOperations(session, key_provider, originals)`, where
`key_provider` is the `KeyProvider` that serve.py already builds in reversible
mode and `originals` is an `OriginalsStore`.

- `pseudonymise`: `Pseudonymizer(key_provider, PostgresMappingStore(session),
  domain=domain).pseudonym(item.type, item.value)` for each item. Any
  exception from the key provider becomes `KeyServiceUnavailable`, as the
  service maps it to 503.
- `open_original`: check the purpose; look up `DocumentKeyRecord` by
  `object_key`. No row, or a row whose `document_id` differs, raises
  `UnknownObject`. Then call `originals.get_original(session, object_key)`.
  `OriginalsKeyUnavailable` becomes `KeyServiceUnavailable`;
  `cryptography.exceptions.InvalidTag`, `ValueError` and `SealedObjectError`
  become `DoesNotOpen`. An object without a key row (a legacy plaintext
  original) therefore refuses as `UnknownObject`, as the service does. No
  caller is affected, because the existing callers keep using `read_original`
  until the switch.
- `delete_document`: the key part of `deletion.delete_document`, in its order
  and with its locks (`docs/reference/lock-order.md`):
  `deletion_keys.doomed(session, document_id, lock=True)`, delete the
  `GrantRecord` rows scoped to the document, `deletion_mappings.remove(session,
  document_id, counts)`, `session.flush()`, `deletion_keys.destroy(session,
  doomed)`. It returns `DeletionResult(keys=len(doomed),
  tokens=counts.pseudonyms, mappings=counts.mappings, grants=<rows
  deleted>)`. It does not commit. `deletion.delete_document` itself is **not**
  changed in this change: the switch rewires it to the interface.

## The service driver

`src/wordsworth/key_operations_service.py`:
`ServiceKeyOperations(client: httpx.Client, objects: ObjectStore)`. It is
synchronous because every caller is, and it ignores the session the factory
passes.

- `pseudonymise`: `POST /v1/pseudonymise` with `{"document_id", "domain",
  "items": [{"type", "value"}]}`. Returns `tokens`.
- `open_original`: check the purpose, `objects.get_raw(object_key)`, then
  `POST /v1/originals/{document_id}/open?object_key=…&purpose=…` with the
  sealed bytes as the body. Returns the response bytes.
- `delete_document`: `DELETE /v1/documents/{document_id}`. Returns
  `DeletionResult(**json)`.
- The client carries `Authorization: Bearer <token>` and the configured
  timeout. The driver does not retry (chosen in this amend): `pseudonymise` is
  idempotent but every `open` counts against the caller's rate limit, so
  whether and how to retry is decided per operation by the switch.
- Its public methods are exactly the three operations. No method, property or
  return value carries key material or ciphertext, and a test asserts it.

## Refusals: one exception each, the same from both drivers

All of these subclass `KeyOperationError` in `key_operations.py`:

| Exception | In-process | Service driver (HTTP) |
|---|---|---|
| `InvalidPurpose` | purpose not in `OPEN_PURPOSES` | same check, before any call |
| `UnknownObject` | no key row, or row of another document | 404 on open |
| `DoesNotOpen` | envelope or header does not open | 409 on open |
| `DomainConflict` | never (see below) | 409 on pseudonymise |
| `DocumentDeleted` | never (see below) | 410 on pseudonymise |
| `RateLimited(retry_after)` | never | 429 on open, `Retry-After` |
| `KeyServiceUnavailable` | key provider or Transit failure | 503, connect error, timeout |
| `KeyServiceRefused(status)` | never | any other non-2xx (401, 413, 422, …) |

The messages carry ids and statuses only, never a value, a token or a key.

## Transaction contract

The factory takes the caller's session: `factory(session) -> KeyOperations`,
the shape serve.py already uses for `anonymizer_factory` and
`grant_store_factory`.

- **In-process: part of the caller's transaction.** `pseudonymise` only
  buffers `pii_mappings` rows on the caller's session (`PostgresMappingStore.put`).
  The driver does not call `mapping_buffer.write_pending` and registers
  nothing in `document_pseudonyms`. The caller stores and links them as it does
  today, with `pseudonym_registry.link(session, document_id, text)` under the
  chain lock, before its own audit record and its commit. A commit without
  that still raises `UnwrittenMappings`. `delete_document` works in the
  caller's session and does not commit. Rolling the caller back undoes both.
  One exception, already true today: a new key the `DurableKeyProvider`
  creates is stored through its own session-factory-backed vault
  (`SessionFactoryKeyVaultStore`), not the caller's session.
- **Service: commits on its own side before it answers.** The service ensures
  the document is known, stores the mappings and registers every token it
  returns in its own registry, in its own transaction. Nothing is buffered on
  the caller's session, so the caller's `pseudonym_registry.link` stores no
  mapping row in wordsworth. A rollback of the caller afterwards leaves the
  service's effect in place.
- **No caller may assume a shared transaction.** What a caller does when its
  own write fails after a service operation committed (ordering,
  compensation) is decided per operation by the switch, which is the change
  that makes callers use the service. Nothing calls the service in this
  change, so nothing here can get it wrong.

Rejected: pretending the service driver joins the caller's transaction (it
cannot, and a test that passes in-process would hide the difference until the
switch); having the in-process driver call `write_pending` itself (it would
store rows for tokens the caller then drops, and take the chain lock before
the caller's other locks, against `lock-order.md`).

## What the contract does not compare

These are the drivers' known differences. The contract tests assert each side
on its own and do not compare them:

1. The transaction behaviour (above): one test per side.
2. Registration: the service registers every returned token; in-process the
   caller links them.
3. `DomainConflict` and `DocumentDeleted` come from the service only. The
   in-process driver does not check a document's state or domain, because its
   callers already run on a live document whose domain they registered.
4. `RateLimited` comes from the service only (`keyservice/limits.py` has no
   in-process counterpart).
5. The batch cap (`KEYSERVICE_PSEUDONYMISE_MAX_ITEMS`) applies to the service
   only, as `KeyServiceRefused(422)`. The driver does not split batches.
6. Audit: the service writes an `access_audit` record per call. The in-process
   driver writes none, and callers' own records are unchanged.
7. A wrapped key that does not unwrap is `DoesNotOpen` through the service and
   `KeyServiceUnavailable` in-process, because wordsworth's `DocumentKeys`
   cannot tell that case from Transit being down.
8. After `delete_document` the service keeps a tombstone (id and domain).

What the tests do compare: the same tokens for the same input with the same
vault (the pin), tokens in item order, the plaintext an open returns,
`UnknownObject` for an unknown object key and for another document's key,
`DoesNotOpen` for tampered sealed bytes, `InvalidPurpose`, and the
`DeletionResult` for a document with one sealed original and linked tokens
(grants: 0 on both sides).

## Configuration

Chosen in this amend: a new module, `src/wordsworth/key_operations_config.py`,
because `config.py` is already 469 lines against the 200-line rule. It reads:

| Variable | Meaning |
|---|---|
| `WORDSWORTH_KEY_OPERATIONS` | `inprocess` (also when unset or empty) or `service` |
| `WORDSWORTH_KEY_SERVICE_URL` | base URL of the key service, e.g. `http://wordsworth-keyservice:8080` |
| `WORDSWORTH_KEY_SERVICE_TOKEN` | the bearer token whose label is in the service's `KEYSERVICE_SERVICE_TOKENS` |
| `WORDSWORTH_KEY_SERVICE_TIMEOUT` | seconds per call, default `30` |

The prefix is `WORDSWORTH_`, because `KEYSERVICE_*` is the service's own
namespace (`keyservice/config.py`). The token is a secret: SOPS+age or
OpenBao, never in code or in a manifest (AGENTS.md). The deploy manifests that
carry it are the switch's.

- `build_factory(...)` returns a `KeyOperationsFactory` for the configured
  driver. For `service` it raises `KeyOperationsConfigError` naming
  `WORDSWORTH_KEY_SERVICE_URL` or `WORDSWORTH_KEY_SERVICE_TOKEN` when one is
  missing, and never prints the token. Tests pass their own `httpx.Client`
  instead (a `fastapi.testclient.TestClient` over the service app is one).
- **At startup** `serve.build_app` calls `key_operations_config.check_startup()`
  before it builds anything else. An unset value or `inprocess` passes.
  `service` refuses to start, because in this change no route uses the
  interface yet, and a setting that silently does nothing is a fallback in
  disguise. The message names `key-service-cutover-switch`, which removes that
  refusal when it rewires the callers. Any other value refuses to start and
  names the value.

## Tests

- **Where.** New modules directly under `tests/`:
  `test_key_operations_contract.py`, `test_key_operations_pin.py`,
  `test_key_operations_config.py`. Not under `tests/keyservice/`: its autouse
  `no_wordsworth_config` fixture poisons `wordsworth.config.settings`, and
  these tests drive wordsworth's side too.
- **Two databases.** The fixtures `keyservice_database_url` and
  `keyservice_session_factory` move, unchanged, from `tests/keyservice/conftest.py`
  to `tests/conftest.py`. pytest still offers them to `tests/keyservice/`
  through conftest chaining.
- **The service in the test.** The service driver gets a
  `TestClient(keyservice.serve.create_app(service_tokens={"tok": "wordsworth"},
  transit_for=lambda kek: FakeTransit()), headers={"Authorization": "Bearer tok"})`,
  as `tests/keyservice/test_api_pseudonymise.py` builds it.
- **Same state on both sides.** For open and delete, each side's fixture seals
  the same plaintext through its own path: in-process
  `OriginalsStore.put_original`, the service `POST /v1/originals/{id}/seal`,
  whose returned sealed bytes the fixture writes with `objects.put(object_key,
  sealed)` on the plain `InMemoryObjectStore` (`put` stores bytes as given). The in-process fixture links its tokens with
  `pseudonym_registry.link`, as a caller does.
- **A skipped run proves nothing.** Both drivers need live Postgres databases.
  On a host without Docker, point `WORDSWORTH_TEST_DATABASE_URL` at one
  (AGENTS.md) and check that none of these tests skipped.

## The pin: tokens depend on the vault

The service imports `Pseudonymizer` and `DurableKeyProvider` from wordsworth,
so a token is the same through either only if the service sees the same keys.
The pin test pseudonymises in-process, copies wordsworth's `key_vault` rows
into the service's `key_vault` table as a fixture (`FakeTransit` uses one fixed
KEK, so the wrapped material unwraps on both sides; not the migration, which is
the switch's), pseudonymises the same value through the service driver and
checks the tokens are equal. Then it changes one key's material in the
service's vault and checks the token differs. No test asserts a token as a
literal. Rejected: a second token implementation in the service (two functions
that must agree forever).

## Maintenance mode

### Why it lives here

The switch's migration copies key state and verifies it. Any write of that
state during the copy would make the copy inconsistent. So there is a mode in
which those writes are refused with a retryable answer that names maintenance,
while search, the console's pages and reveal keep working. It lives in the
seam so it is built and tested before anything depends on it.

### State: derived from the key-lifecycle stream

Chosen in this amend, from the two options the architect named. The state is
the latest `maintenance_entered` or `maintenance_left` event in
`key_lifecycle_events`, appended with `key_audit_pg.append` (its own chain
lock, 4772). No event means off. The two action names are constants in
`key_audit.py` next to the others. The payload is `{}` and the actor is who
switched. No new table, no column, no migration.

Why: the architecture's rule is that state is derived from the append-only
trail (`documents.current_state` from the latest audit record), and entering
and leaving have to be recorded anyway. The document chain cannot hold the
event, because `audit_records.document_id` is a NOT NULL foreign key. The
key-lifecycle stream exists for exactly these document-less facts
(`models.py`, `KeyLifecycleEvent`). Rejected: a settings row (mutable state
beside an append-only record of the same fact, so two sources); an environment
flag (per process, read at start, needs a restart, can differ per replica).

**Read on every check, no cache.** `maintenance.is_on(session)` runs one query,
`SELECT action FROM key_lifecycle_events WHERE action IN (…) ORDER BY seq DESC
LIMIT 1` (on the indexed `action` column). So "every replica follows at once"
holds without a staleness bound. Only paused writes pay for it. Reads do not
check.

The switch's migration copies the key-lifecycle stream into the service. The
maintenance events go along with it; they carry no value.

### The command

odin decided a command with the state in the database. It is a server-side
console script, `wordsworth-maintenance` (entry point
`wordsworth.maintenance_cli:main` in `pyproject.toml`), run where wordsworth's
database is reachable, like `wordsworth-delete`:

```
wordsworth-maintenance on --actor <who>
wordsworth-maintenance off --actor <who>
wordsworth-maintenance status
```

- `on` and `off` append the event and commit. When the state is already the
  asked one they write nothing and say so. Both exit 0.
- `status` prints one JSON line:
  `{"maintenance": "on"|"off", "since": "<ts>"|null, "actor": "<who>"|null}`,
  from the latest event.
- `--actor` is required for `on` and `off` and recorded as the event's actor.
  There is no further role check: the command removes nothing and refuses no
  read, and whoever can run it already holds wordsworth's database
  credentials.
- The switch's migration calls `maintenance.switch_on(session, actor=...)` and
  `switch_off` directly.

Why not `wordsworth maintenance …` as odin literally wrote it: `wordsworth`
(`client.py`) is the stdlib HTTP client with no database access. A subcommand
there would need a new HTTP admin route with its own authorisation, a new
surface this change does not need. The `wordsworth-<verb>` scripts are the
repo's precedent for a command that writes the database. The decision itself
(a command, state in the database, audited, off by default) is unchanged.

### The refusal

The one shared check is `maintenance.refuse_if_on(session)`. It raises
`maintenance.MaintenanceOn`, whose message is
`maintenance: writes are paused, retry later`.

- **HTTP:** status `503`, header `Retry-After: 60`, body `{"detail":
  "maintenance: writes are paused, retry later"}`. This is the same answer for
  API and console routes. `503` with `Retry-After` is what the `wordsworth`
  client already retries (`client.py`, `_retry_after`, capped at 60 s).
- **CLI:** the message on stderr and exit code `75` (`EX_TEMPFAIL`).

### What pauses: 17 routes

Every route that writes state the switch copies (keys, document keys,
mappings, the token registry, document registration, roles, group mappings,
grants):

| Method | Path | Writes |
|---|---|---|
| POST | `/ingest` | documents, keys, mappings, registry |
| POST | `/reprocess` | mappings, registry |
| POST | `/datasets/pseudonymize` | mappings, a registered dataset document |
| DELETE | `/documents/{document_id}` | removes keys, mappings, registry, grants (odin) |
| DELETE | `/dossiers/{dossier_id}` | the same per member document (odin) |
| POST | `/roles` | roles |
| PUT | `/roles/{name}/types` | roles |
| POST | `/roles/{name}/deactivate` | roles |
| POST | `/roles/{name}/activate` | roles |
| PUT | `/group-roles/{group}/{role}` | group mappings |
| DELETE | `/group-roles/{group}/{role}` | group mappings |
| POST | `/grants` | grants |
| POST | `/grants/{grant_id}/revoke` | grants |
| POST | `/console/roles` | roles |
| POST | `/console/roles/switch` | roles |
| POST | `/console/group-roles` | group mappings |
| POST | `/console/group-roles/delete` | group mappings |

**Not paused, on purpose:** every GET (search, hybrid, ask, export, state, the
console's pages, `/console/roles` and `/group-roles` reads included); reveal
and `reveal.pdf`; feedback, topics, topic labels, summaries, the console's
topic and combination writes; console login. None of these writes a row of the
kinds above. Feedback and reveal write document audit records, which the switch
does not copy. This settles the console contradiction: the console stays
reachable and its pages answer as before, while its four role writes refuse
like the API routes they mirror.

### How the HTTP gate works

- `read_gate.MaintenanceGate(session_factory)` is a `Gate` subclass named
  `maintenance`. Its call opens a short session and calls
  `maintenance.refuse_if_on`, turning `MaintenanceOn` into the 503 above. It is
  built once in `create_app` with the other gates.
- Each paused route declares it **last** in `dependencies=[…]`, and is
  registered with `route_class_override=read_gate.GateFirst`, as `/ingest`
  already is. That makes the refusal come before FastAPI reads a form or JSON
  body, so a refused upload is never spooled. On a route that also declares a
  caller-right gate (`/ingest`'s `corpus-read`, `/datasets/pseudonymize`'s
  `grant-admin`), that gate's 403 comes first. On a route whose right is
  checked in its body (the grant, role and console role routes), the 503
  comes first. It tells an unauthorised caller only that writes are paused.
- `read_gate.gate_of` skips the maintenance gate, so the existing inventory
  checks keep seeing the caller-right gate. A new
  `read_gate.declares_maintenance(route) -> bool` reports it.
- `tests/route_rows.py`: `Row` gains `paused: bool = False`, and it is set on
  exactly the 17 rows above. `tests/route_inventory.py` gains
  `paused_mismatch(routes)`: rows whose `paused` differs from
  `declares_maintenance(route)`, in either direction. `tests/test_route_inventory.py`
  asserts it is empty.
- An app-level exception handler maps a `MaintenanceOn` raised inside a route
  (from the module checks below) to the same 503. The `/ingest` per-file loop
  re-raises `MaintenanceOn` instead of recording it as a per-file failure.
- The gate code lives in `maintenance.py` and `read_gate.py`. `api.py` and
  `console_roles.py` only gain the declarations.

### Writers outside a route

odin decided that the same check guards the writers that do not pass a route
gate. Chosen in this amend: `wordsworth-seal-originals` is added, because it
writes `document_keys`, which the switch copies. The check is called at these
points, before the first write of each unit:

| Module (entry point) | Where |
|---|---|
| `reprocess.py` (behind `POST /reprocess`) | start of `run`, and before each document |
| `ingest_existing.py` (behind `POST /ingest`) | start of `deliver` |
| `backfill_pseudonyms.py` (`wordsworth-backfill-pseudonyms`) | start of `run`, and before each document's transaction |
| `ingest_corpus.py` (`wordsworth-ingest`) | before each document |
| `delete_cli.py` (`wordsworth-delete`) | start of `run` and `run_dossier`, and before each document in `run` |
| `seal_originals.py` (`wordsworth-seal-originals`) | start of `run`, and before each object |

Each CLI `main` turns `MaintenanceOn` into the stderr message and exit 75.
Documents committed before the check stay committed; nothing after it is
written. A `--dry-run` is not refused, because it writes nothing.

Not guarded, because they write no key, mapping, registry, role,
group-mapping or grant row: `wordsworth-release-deleted-keys` (a deleted
document's `object_key`), `wordsworth-sealed-orphans` (objects with no key
row), `wordsworth-dedupe`, `wordsworth-backfill-dossier`,
`wordsworth-dossier-*`, `wordsworth-backfill-filenames`,
`wordsworth-backfill-passages`, `wordsworth-measure-combinations` (read only),
`wordsworth-init`.

### In flight

A request or a run that passed its check before `on` committed finishes the
unit it is in (the request, or the current document). `on` does not wait for
it. How long the migration waits before it copies is the switch's to decide.
This change only guarantees that nothing starts a new unit after `on`.

### Deletion is paused

odin decided this: deletion removes keys and mappings the migration copies,
so pausing it means the switch's verification needs no tolerance for a
deletion in the middle of the copy. Reveal, search and the console's pages
stay up.
