# Tasks

Nothing here touches the switch or the drop, and no existing caller is
rewired to the interface. Every name, signature, status and path below is
decided in `design.md`. Every new module stays at or under 200 lines
(AGENTS.md). Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at one when Docker cannot run containers, and
check that none of the tests named here skipped.

## 1. The interface and its two drivers

- [ ] `src/wordsworth/key_operations.py`: `Item`, `DeletionResult`, the
      `KeyOperations` Protocol with `pseudonymise`, `open_original` and
      `delete_document` as in `design.md` "The interface", the
      `KeyOperationsFactory` alias, `OPEN_PURPOSES`, and the exceptions of
      `design.md` "Refusals" under `KeyOperationError`. Proved by: a test
      that `OPEN_PURPOSES == wordsworth.keyservice.api_open.PURPOSES`.
- [ ] `src/wordsworth/key_operations_inprocess.py`:
      `InProcessKeyOperations(session, key_provider, originals)` as in
      `design.md` "The in-process driver". `deletion.delete_document` is not
      changed. Proved by: the contract tests (§3).
- [ ] `src/wordsworth/key_operations_service.py`:
      `ServiceKeyOperations(client, objects)` as in `design.md` "The service
      driver", with the status-to-exception mapping of "Refusals" and no
      retries. Proved by: the contract tests, and a test that its public
      attributes are exactly the three operations, so it has no method or
      property that returns key material or ciphertext.

## 2. Configuration

- [ ] `src/wordsworth/key_operations_config.py` reads the four
      `WORDSWORTH_KEY_*` variables of `design.md` "Configuration" and offers
      `build_factory(...)` and `check_startup()`. `serve.build_app` calls
      `check_startup()` first. `config.py` does not grow. Proved by
      `tests/test_key_operations_config.py`: unset and `inprocess` pass
      `check_startup()`; `service` refuses with a message naming
      `key-service-cutover-switch`; an unknown value refuses and names it;
      `build_factory` for `service` without a URL, or without a token, raises
      `KeyOperationsConfigError` naming the missing variable and the token
      appears in no message; `build_factory` for `inprocess` returns a factory
      whose product is an `InProcessKeyOperations`.

## 3. Contract tests

- [ ] Move `keyservice_database_url` and `keyservice_session_factory`
      unchanged from `tests/keyservice/conftest.py` to `tests/conftest.py`.
      Proved by: the `tests/keyservice/` suite still passes.
- [ ] `tests/test_key_operations_contract.py`, one module parametrised over
      both drivers, set up as in `design.md` "Tests". Proved by tests that
      both drivers give: tokens in item order and equal across drivers for the
      same vault; the original's plaintext from `open_original`;
      `UnknownObject` for an unknown object key and for another document's
      object key; `DoesNotOpen` for tampered sealed bytes; `InvalidPurpose`
      for a purpose outside the list, with nothing read from the store and no
      call to the service; and an equal `DeletionResult` for a document with
      one sealed original and linked tokens.
- [ ] The transaction contract, one test per side (`design.md` "Transaction
      contract"): in-process, after `pseudonymise` and then a caller rollback,
      no `pii_mappings` row exists for the returned tokens, and after
      `delete_document` and a rollback the key row and mappings are still
      there; through the service, after `pseudonymise` and a caller rollback
      the service's `document_tokens` holds the tokens, and after
      `delete_document` and a caller rollback the service's key row is gone.
- [ ] The service-only refusals each have a test on the service driver alone:
      `DomainConflict` (409), `DocumentDeleted` (410), `RateLimited` with
      `retry_after` (429), `KeyServiceRefused` (a wrong token, 401), and
      `KeyServiceUnavailable` (a client whose transport raises
      `httpx.ConnectError`).
- [ ] Reveal is not in the interface and its routes are unchanged. Proved by:
      `tests/test_reveal_authorize_first.py` unchanged and green.

## 4. The pin

- [ ] `tests/test_key_operations_pin.py` as in `design.md` "The pin". Proved
      by: equal tokens with the vault rows copied, and a different token after
      one key's material is changed in the service's vault. Both tests are
      reported as run, not skipped, and neither asserts a token as a literal.

## 5. Maintenance: state and command

- [ ] `src/wordsworth/maintenance.py`: `is_on`, `switch_on`, `switch_off`,
      `refuse_if_on`, `MaintenanceOn`. The state is derived from
      `key_lifecycle_events` as in `design.md` "State". The two action
      constants go in `key_audit.py`. Proved by tests in
      `tests/test_maintenance_mode.py`: a fresh database is off and accepts
      writes; `switch_on` then `is_on` is true and one event with payload `{}`
      and the actor exists; a second `switch_on` writes no event;
      `switch_off` restores off; `key_audit_pg.verify_chain` passes after
      both.
- [ ] `src/wordsworth/maintenance_cli.py` and the entry point
      `wordsworth-maintenance` in `pyproject.toml`, as in `design.md` "The
      command". Proved by tests of `main(["on", "--actor", "x"])`,
      `main(["status"])` (the JSON line) and `main(["off", "--actor", "x"])`,
      and that `on` without `--actor` exits 2 and writes nothing.

## 6. Maintenance: the HTTP gate

- [ ] `read_gate.MaintenanceGate`, `read_gate.declares_maintenance`, and
      `gate_of` skipping the maintenance gate, as in `design.md` "How the HTTP
      gate works". The gate is declared last on exactly the 17 routes of
      "What pauses", each registered with `route_class_override=GateFirst`,
      plus the app-level `MaintenanceOn` handler and the `/ingest` re-raise.
      Proved by: `Row.paused` set on those 17 rows in `tests/route_rows.py`,
      `paused_mismatch` in `tests/route_inventory.py`, and
      `tests/test_route_inventory.py` asserting it is empty. That test fails
      if a paused route loses its gate or an unpaused route gains one.
- [ ] Each paused route refuses with 503, `Retry-After: 60` and the detail
      naming maintenance, and nothing is written. Proved by: a test per route
      in `tests/test_maintenance_mode.py` that the row counts of `documents`,
      `audit_records`, `pii_mappings`, `document_pseudonyms`, `document_keys`,
      `grants`, `roles` and `group_roles` are unchanged after the request.
- [ ] The refusal comes before the body is read. Proved by: a test next to
      `tests/test_ingest_gate.py`, using its technique, that an `/ingest`
      upload in maintenance gets the 503 with its body unread.
- [ ] Every replica follows without a restart. Proved by: a test with two
      `create_app` instances on one database: after `switch_on` both refuse
      `POST /grants`, and after `switch_off` both accept it.
- [ ] Reads stay up. Proved by: tests that in maintenance `GET /search`,
      `GET /console` and `GET /console/roles` answer as with maintenance off,
      and that `POST /documents/{id}/reveal` decides as before
      (`tests/test_reveal_authorize_first.py` stays green).

## 7. Maintenance: writers outside a route

- [ ] `maintenance.refuse_if_on` is called at the points in the table of
      `design.md` "Writers outside a route" (`reprocess.py`,
      `ingest_existing.py`, `backfill_pseudonyms.py`, `ingest_corpus.py`,
      `delete_cli.py`, `seal_originals.py`). Each CLI `main` turns
      `MaintenanceOn` into the message on stderr and exit 75. Proved by: one
      test per writer, in `tests/test_maintenance_writers.py`, that with
      maintenance on it raises (or, for a CLI, exits 75) before any write:
      the same row counts as §6 and, for `seal_originals`, the object store,
      are unchanged; a `--dry-run` of `wordsworth-delete` still reports.

## 8. Docs (code without docs fails CI)

- [ ] `docs/how-to/key-service.md`: wordsworth's side (the four
      `WORDSWORTH_KEY_*` variables, the token as a SOPS+age/OpenBao secret,
      `service` refused until the switch), the transaction difference, and
      the list of what the contract does not compare.
- [ ] `docs/reference/architecture.md`: the seam (the three operations, why
      not `KeyProvider` / `MappingStore`, the transaction contract) and
      maintenance mode (state from the key-lifecycle stream, the 17 routes).
- [ ] `docs/reference/cli.md`: a `wordsworth-maintenance` section (on, off,
      status, `--actor`, the JSON line), and exit 75 in maintenance for
      `wordsworth-ingest`, `wordsworth-delete`,
      `wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals`.
- [ ] `docs/reference/ingest.md`, `docs/how-to/grants.md` and
      `docs/how-to/deleting-documents.md`: the 503 in maintenance, before the
      body is read.

## 9. Roadmap

- [ ] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified" says the seam is built, with the build PR as
      evidence; the item stays `open`. Proved by: the file parses as YAML and
      the item's status is still `open`.
