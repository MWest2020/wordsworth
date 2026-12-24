# Tasks

Prerequisite: `key-service-cutover-seam` and `key-service-cutover-maintenance`
are archived (both are, under `openspec/changes/archive/`). Stop if either is
missing. Every name, path and rule below is decided in `design.md`. Every new
module stays at or under 200 lines; do not touch `key_audit.py` (199 lines),
`config.py`, `api.py` or `grants.py`. Database tests need a live Postgres:
point `WORDSWORTH_TEST_DATABASE_URL` at a private database when Docker cannot
run containers, and check that none of the tests named here skipped.

## 1. The copy

- [x] `cutover_copy_tables.py`: the table map of `design.md` (known documents
      with domain and tombstone, vault, mappings, document keys, the registry
      with `copied_minted` / `copied_backfilled`), in batches, `known_documents`
      first. Proved by: a test that seeds wordsworth with a live document, a
      deleted one, a legacy one without a domain in its `register` record,
      minted and backfilled registry rows, a retired and an active key, and a
      sealed and an unsealed key row, copies, and asserts each service row.
- [x] `cutover_copy_verify.py`: the six checks of `design.md`, returning a
      `CopyReport` of counts and failed check names. Proved by
      `tests/test_cutover_copy_mismatch.py`, one test per check with one
      injected mismatch each (a missing row, a changed wrapped key, a mapping
      the service side decrypts differently, an original whose service-side
      key does not open it, a changed domain, a token in a live document's
      text with no registry row), each failing exactly that check.
- [x] `cutover_copy_keys.py`: both key paths from the settings in `design.md`,
      injectable for tests; verification looks keys up by `key_id` only and
      never mints. Proved by: a test that the service's `key_vault` row count
      is unchanged by a verification, including one with a missing `key_id`.

## 2. The command

- [x] `cutover_copy.py` and `cutover_copy_cli.py`, entry point
      `wordsworth-cutover-copy` with `copy --actor`, `rehearse --actor` and
      `verify`. Proved by tests in `tests/test_cutover_copy_copy.py` (the
      passing paths) and `tests/test_cutover_copy_failure.py` (the refusals
      and the failed check), shared seed and `sides` fixture in
      `tests/conftest.py` or `tests/cutover_copy_support.py`:
      - `copy` with maintenance off exits 2 and writes nothing on either side;
      - `copy` or `rehearse` with any copied service table non-empty exits 2,
        names the table, and writes nothing;
      - a failed check exits 1, and afterwards the five service tables are
        empty and wordsworth's row counts and both chain heads are unchanged;
      - `rehearse` on a clean seed exits 0, `committed` false, and leaves both
        sides unchanged;
      - `copy` on a clean seed exits 0, `committed` true, one `cutover_copied`
        event on each side with the payloads of `design.md`, and
        `key_audit_pg.verify_chain` and `keyservice.lifecycle.verify_lifecycle_chain`
        both pass;
      - the window event payloads use the field names of `design.md`
        (`lifecycle_head_seq`, `lifecycle_head_hash`, `audit_head_seq`,
        `audit_head_hash` on the service side; `service_event_seq`,
        `service_event_hash` on wordsworth's), none named like a
        `key_audit_pg._ENVELOPE` field;
      - a range containing the `cutover_copied` event, exported with
        `key_audit_export` and verified, passes;
      - `verify` after a `copy` exits 0 and writes nothing; after a row is
        changed it exits 1;
      - the service side pointed at wordsworth's database exits 2.
- [x] Nothing switches: `key_operations_config._SWITCH_CHANGE` becomes
      `key-service-cutover-operations`, and `service` still refuses to start.
      Proved by: `tests/test_key_operations_config.py` matching the new name.
- [x] No value, token or key in output or logs. Proved by
      `tests/test_cutover_copy_hygiene.py`: a run of each mode, including a
      failing one, with `caplog` and `capsys`, asserts that none of the seeded
      clear values, tokens, key material or the two database passwords
      appears.

- [x] Test files stay within the cap (the reviewer blocked on a 225-line
      `tests/test_cutover_copy.py`): no file under `tests/` named
      `test_cutover_copy*` or holding the shared helpers exceeds 200 lines, and
      no single `tests/test_cutover_copy.py` remains. Proved by running
      `wc -l src/wordsworth/cutover_copy*.py tests/test_cutover_copy*.py
      tests/cutover_copy_support.py tests/conftest.py` before finishing (the
      conftest only if the shared fixtures went there and it was changed), with
      every count at or under 200, and by the four `test_cutover_copy_*.py` files
      running with none skipped.

## 3. Docs, in the same PR

- [x] `docs/reference/cli.md`: a `wordsworth-cutover-copy` section (modes,
      settings read, exit codes, the JSON report).
- [x] `docs/how-to/key-service.md`: a "Copying wordsworth's key state" section
      (rehearse first; backfill the registry if check 6 fails; `copy` only
      inside the maintenance window of the cutover, once
      `key-service-cutover-operations` is in the deployed image; the residual
      of a shell holding both credentials; a line that a check 4 failure
      during a rehearsal may be a concurrent reseal, so re-run before acting
      on it; recreating the service database for
      a second copy), and the two references to `key-service-cutover-switch`
      updated to the three changes.
- [x] `docs/reference/lock-order.md`: the copy's locks (wordsworth 4772 for
      its event; service 4781 for the run, 4783 for its event).
- [x] `docs/reference/architecture.md`: the three references to
      `key-service-cutover-switch` name `key-service-cutover-copy` (the
      migration) or `key-service-cutover-operations` (the callers).
- [x] `src/wordsworth/maintenance.py` docstring: the migration is
      `key-service-cutover-copy`.

Proved by: the CI docs check.
