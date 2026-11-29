# Tasks

Nothing here touches the switch or the drop, and no existing caller is
rewired to the interface. Every name, signature, status and path below is
decided in `design.md`. Every new module stays at or under 200 lines
(AGENTS.md). Split a test module before it passes 200 lines too. Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at one when Docker cannot run containers, and
check that none of the tests named here skipped.

## 1. The interface and its two drivers

- [x] `src/wordsworth/key_operations.py`: `Item`, `DeletionResult`, the
      `KeyOperations` Protocol with `pseudonymise`, `open_original` and
      `delete_document` as in `design.md` "The interface", the
      `KeyOperationsFactory` alias, `OPEN_PURPOSES`, and the exceptions of
      `design.md` "Refusals" under `KeyOperationError`. Proved by: a test
      that `OPEN_PURPOSES == wordsworth.keyservice.api_open.PURPOSES`.
- [x] `src/wordsworth/key_operations_inprocess.py`:
      `InProcessKeyOperations(session, key_provider, originals)` as in
      `design.md` "The in-process driver". `deletion.delete_document` is not
      changed. Proved by: the contract tests (§3).
- [x] `src/wordsworth/key_operations_service.py`:
      `ServiceKeyOperations(client, objects)` as in `design.md` "The service
      driver", with the status-to-exception mapping of "Refusals" and no
      retries. Proved by: the contract tests, and a test that its public
      attributes are exactly the three operations, so it has no method or
      property that returns key material or ciphertext.

## 2. Configuration

- [x] `src/wordsworth/key_operations_config.py` reads the four
      `WORDSWORTH_KEY_*` variables of `design.md` "Configuration" and offers
      `build_factory(...)` and `check_startup()`. `serve.build_app` calls
      `check_startup()` first. `config.py` does not grow. Proved by
      `tests/test_key_operations_config.py`: unset and `inprocess` pass
      `check_startup()`; `service` refuses with a message naming
      `key-service-cutover-switch`; an unknown value refuses and names it;
      `build_factory` for `service` without a URL, or without a token, raises
      `KeyOperationsConfigError` naming the missing variable and the token
      appears in no message; `build_factory(key_provider=…, originals=…)` for
      `inprocess` returns a factory whose product is an
      `InProcessKeyOperations`.

## 3. Contract tests

- [x] Move `keyservice_database_url` and `keyservice_session_factory` from
      `tests/keyservice/conftest.py` to `tests/conftest.py`, importing the
      service's helpers as `keyservice_db` (`design.md` "Tests"), and add
      `tests/key_operations_fixtures.py`. Proved by: the `tests/keyservice/`
      suite still passes and `uv run ruff check src/ tests/` is clean.
- [x] `tests/test_key_operations_contract.py`, one module parametrised over
      both drivers, set up as in `design.md` "Tests". Proved by tests that
      both drivers give: one token per item in item order, and the same token
      for a repeated value; the original's plaintext from `open_original`;
      `ObjectMissingError` for an object key with nothing stored;
      `UnknownObject` for an object key with bytes stored but no key row, and
      for another document's object key; `DoesNotOpen` for tampered sealed
      bytes and for unsealed bytes under a key row; `InvalidPurpose` for a
      purpose outside the list, with nothing read from the store and no call
      to the service; and an equal `DeletionResult` for a document with one
      sealed original and linked tokens. Equal tokens across drivers are §4's.
- [x] The transaction contract, one test per side (`design.md` "Transaction
      contract"): in-process, after `pseudonymise` and then a caller rollback,
      no `pii_mappings` row exists for the returned tokens, and after
      `delete_document` and a rollback the key row and mappings are still
      there; through the service, after `pseudonymise` and a caller rollback
      the service's `document_tokens` holds the tokens, and after
      `delete_document` and a caller rollback the service's key row is gone.
- [x] The service-only refusals each have a test on the service driver alone,
      in `tests/test_key_operations_service_refusals.py`:
      `DomainConflict` (409), `DocumentDeleted` (410), `RateLimited` with
      `retry_after` (429, with `KEYSERVICE_OPEN_BURST=1`), `KeyServiceRefused`
      (a wrong token, 401), and
      `KeyServiceUnavailable` (a client whose transport raises
      `httpx.ConnectError`).
- [x] Reveal is not in the interface and its routes are unchanged. Proved by:
      `tests/test_reveal_authorize_first.py` unchanged and green.

## 4. The pin

- [x] `tests/test_key_operations_pin.py` as in `design.md` "The pin". Proved
      by: equal tokens with the vault rows copied, and a different token after
      one key's material is changed in the service's vault. Both tests are
      reported as run, not skipped, and neither asserts a token as a literal.

## 5. Docs (code without docs fails CI)

- [x] `docs/how-to/key-service.md`: wordsworth's side (the four
      `WORDSWORTH_KEY_*` variables, the token as a SOPS+age/OpenBao secret,
      `service` refused until the switch), the transaction difference, and
      the list of what the contract does not compare.
- [x] `docs/reference/architecture.md`: the seam (the three operations, why
      not `KeyProvider` / `MappingStore`, the transaction contract).

## 6. Roadmap

- [x] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified" says the seam is built, with the build PR as
      evidence; the item stays `open`. Proved by: the file parses as YAML and
      the item's status is still `open`.
