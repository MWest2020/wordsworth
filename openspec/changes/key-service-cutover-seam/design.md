# Design

Every point a builder would otherwise have to guess is decided here. Where
odin's decisions on #564 settled a point, the section says so. "Chosen in this
amend" marks a point neither the architect nor odin settled; the choice is the
one most consistent with ADR-0009 and the switch and drop changes.

Maintenance mode was part of this change until the builder ran out of budget
on 29 Nov (#564) with the seam done and maintenance half done. It is now its
own change, `key-service-cutover-maintenance`, with the same decisions.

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
mode and `originals` is an `OriginalsStore` (its `.objects` and `.keys` are
public).

- `pseudonymise`: `Pseudonymizer(key_provider, PostgresMappingStore(session),
  domain=domain).pseudonym(item.type, item.value)` for each item. Any
  exception from the key provider becomes `KeyServiceUnavailable`, as the
  service maps it to 503.
- `open_original`, in this order, the same order as the service driver plus
  the service route (`keyservice/api_open.py`):
  1. purpose not in `OPEN_PURPOSES`: `InvalidPurpose`;
  2. `stored = originals.objects.get_raw(object_key)`; a missing object raises
     `ObjectMissingError` unchanged;
  3. look up `DocumentKeyRecord` by `object_key`; no row, or a row whose
     `document_id` differs: `UnknownObject`;
  4. `key = originals.keys.unwrap(session, object_key)`;
     `OriginalsKeyUnavailable` becomes `KeyServiceUnavailable`;
  5. `originals_envelope.open(key.material, key.key_id, object_key, stored)`;
     `cryptography.exceptions.InvalidTag` and `ValueError` (which it raises
     for bytes without the sealed header) become `DoesNotOpen`.

  It does **not** call `OriginalsStore.get_original`, which returns unsealed
  bytes as plaintext. The service refuses them (409), and so does this
  driver (`DoesNotOpen`). No existing caller is affected: they keep using
  `read_original` until the switch.
- `delete_document`: when wordsworth has no `documents` row for the id, it
  returns `DeletionResult(0, 0, 0, 0)` and does nothing (the service also
  answers zeros for a document it never saw). Otherwise it does the key part
  of `deletion.delete_document`, in its order and with its locks
  (`docs/reference/lock-order.md`):
  1. `_, doomed = deletion_keys.doomed(session, document_id, lock=True)`
     (it returns `(former_key, keys)`);
  2. delete the `GrantRecord` rows scoped to the document, counting them;
  3. `counts = DeletionCounts()`;
     `deletion_mappings.remove(session, document_id, counts, dry_run=False)`;
  4. `session.flush()`; `deletion_keys.destroy(session, doomed)`;
     `originals.keys.evict(doomed)`.

  It returns `DeletionResult(keys=len(doomed), tokens=counts.pseudonyms,
  mappings=counts.mappings, grants=<rows deleted>)` and does not commit.
  `deletion.delete_document` itself is **not** changed in this change: the
  switch rewires it to the interface.

## The service driver

`src/wordsworth/key_operations_service.py`:
`ServiceKeyOperations(client: httpx.Client, objects: ObjectStore)`. It is
synchronous because every caller is, and it ignores the session the factory
passes.

- `pseudonymise`: `POST /v1/pseudonymise` with `{"document_id", "domain",
  "items": [{"type", "value"}]}`. Returns `tokens`.
- `open_original`: check the purpose (`InvalidPurpose`, nothing read or
  sent), `objects.get_raw(object_key)` (a missing object raises
  `ObjectMissingError` unchanged, nothing sent), then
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
9. A data key another live document still claims: in-process keeps it
   (`deletion_keys.doomed` filters it out), the service destroys every key row
   carrying the document's id.
10. Input validation on pseudonymise: the service refuses a `type` outside
    `[A-Za-z0-9_]+` and an empty domain or one containing `/` with 422
    (`KeyServiceRefused(422)`); in-process accepts them.

What the contract module compares: one token per item in item order, the
same token within one driver for a repeated value, the plaintext an open
returns, `ObjectMissingError` for an object key with nothing stored,
`UnknownObject` for an object key with bytes stored but no key row (the test
stores bytes there first) and for another document's key,
`DoesNotOpen` for tampered sealed bytes, `InvalidPurpose`, and the
`DeletionResult` for a document with one sealed original and linked tokens
(grants: 0 on both sides). Equal tokens across the two drivers need the same
vault on both sides. The pin test proves that, so the contract module does
not repeat it.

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

- `build_factory(*, key_provider=None, originals=None, objects=None,
  client: httpx.Client | None = None) -> KeyOperationsFactory` reads the
  variables when it is called and returns a factory for the configured
  driver. `inprocess` needs `key_provider` and `originals` and returns
  `lambda session: InProcessKeyOperations(session, key_provider, originals)`.
  `service` needs `objects`. Without `client` it builds `httpx.Client(base_url=
  URL, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=TIMEOUT)`. It
  raises `KeyOperationsConfigError` naming `WORDSWORTH_KEY_SERVICE_URL` or
  `WORDSWORTH_KEY_SERVICE_TOKEN` when one is missing, and never prints the
  token. Tests pass their own `client` (a `fastapi.testclient.TestClient`
  over the service app is an `httpx.Client`).
- **At startup** `serve.build_app` calls `key_operations_config.check_startup()`
  before it builds anything else. It raises `KeyOperationsConfigError`. An
  unset value or `inprocess` passes. `service` refuses to start while no caller
  is wired to the interface, which is true for this whole change, because a
  setting that silently does nothing is a fallback in disguise. The message
  names `key-service-cutover-switch`, which wires the callers and removes that
  refusal. Any other value refuses to start and names the value.

## Tests

- **Where.** New modules directly under `tests/`, each at or under 200 lines:
  `key_operations_fixtures.py` (the shared two-database and service-client
  helpers), `test_key_operations_contract.py`,
  `test_key_operations_service_refusals.py`, `test_key_operations_pin.py`,
  `test_key_operations_config.py`. Not under `tests/keyservice/`: its autouse
  `no_wordsworth_config` fixture poisons `wordsworth.config.settings`, and
  these tests drive wordsworth's side too.
- **Two databases.** The fixtures `keyservice_database_url` and
  `keyservice_session_factory` move from `tests/keyservice/conftest.py` to
  `tests/conftest.py`. Their bodies stay the same, but they import the
  service's helpers as `from wordsworth.keyservice import db as keyservice_db`
  (`keyservice_db.make_engine`, `keyservice_db.init_schema`,
  `keyservice_db.make_session_factory`): `tests/conftest.py` already imports
  wordsworth's own `make_engine`/`init_schema`/`make_session_factory`, and
  those names must not be shadowed. The imports the fixtures used are
  removed from `tests/keyservice/conftest.py`. pytest still offers the
  fixtures to `tests/keyservice/` through conftest chaining.
- **The service in the test.** The service driver gets
  `TestClient(keyservice.serve.create_app(keyservice_db.make_engine(keyservice_database_url),
  service_tokens={"tok": "wordsworth"}, transit_for=lambda kek: FakeTransit()),
  headers={"Authorization": "Bearer tok"})`. The engine is passed so the app
  never reads `KEYSERVICE_DATABASE_URL`. The `TestClient` is used **without**
  entering its context manager, so the lifespan's refuse-to-start checks
  (which compare against `WORDSWORTH_DATABASE_URL`) do not run. For the
  `RateLimited` test, `KEYSERVICE_OPEN_BURST=1` is set with `monkeypatch`
  before the first open.
- **Same state on both sides.** For open and delete, each side's fixture seals
  the same plaintext through its own path: in-process
  `OriginalsStore.put_original`, the service `POST /v1/originals/{id}/seal`,
  whose returned sealed bytes the fixture writes with `objects.put(object_key,
  sealed)` on the plain `InMemoryObjectStore` (`put` stores bytes as given).
  The in-process fixture creates the wordsworth `documents` row and links its
  tokens with `pseudonym_registry.link`, as a caller does.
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
