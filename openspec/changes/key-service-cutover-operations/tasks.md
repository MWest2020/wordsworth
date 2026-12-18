# Tasks

Prerequisite: `key-service-cutover-copy` is archived. Stop if it is not.
Every name and rule is in `design.md`. New modules only, each at or under 200
lines; `api.py` and `grants.py` get call-site edits only. Database tests need
a live Postgres; check that none of the tests named here skipped.

## 1. Seal and open

- [ ] `KeyOperations.seal` in both drivers, with `ObjectClaimed`. Proved by:
      contract tests (same plaintext opens after either seal) and a refusal
      test per status.
- [ ] `originals_io.write_original` / `read_original` over `KeyOperations`;
      the five writers and every reader moved, each with its purpose;
      `originals_from_config` removed. Proved by: a test per caller with the
      service driver, and a test that with the service driver no
      `DocumentKeys`, `OriginalsStore` or Transit is built for originals.

## 2. Pseudonymise

- [ ] `token_source.py` (`KeyedTokens`, `CollectingTokens`) and
      `token_resolve.py`; `Pseudonymizer` and `ReversibleAnonymizer` take a
      token source. Proved by: the existing anonymizer tests unchanged and
      green in-process; a test that the service driver yields the same text as
      in-process for the same vault (the seam's pin, through the resolver); a
      test with more items than `WORDSWORTH_KEY_SERVICE_MAX_ITEMS` (several
      slices); a test that a failing slice stores nothing.
- [ ] Every anonymizer caller runs the resolver before it stores and links.
      Proved by: a process and a reprocess test with the service driver.
- [ ] Dataset route answers 503 with the service driver;
      `wordsworth-backfill-pseudonyms` exits 2 with it. Proved by: tests.

## 3. Box map, delete, failure policy

- [ ] `compute_box_map` from the resolver's pairs with the service driver.
      Proved by: a test that builds a box map with no call returning a clear
      value or decrypting a mapping.
- [ ] Delete through the service in the order of `design.md`. Proved by: a
      test that a failure after the service call leaves a rerun that finishes,
      and that the `deleted` record carries the service's counts.
- [ ] 429 and 503 per `design.md`. Proved by: a test per policy (processing
      retry and give-up, route 429 with `Retry-After`, route 503).
- [ ] Failure ordering per operation as in the table in `design.md`. Proved
      by: a test per row.

## 4. Startup, rollback

- [ ] The startup refusal keeps refusing `service`, naming reveal (#524).
      Proved by: `tests/test_key_operations_config.py`.
- [ ] `wordsworth-cutover-copy back`. Proved by: a two-database test that
      copies, mints and deletes through the service, copies back, and reveals
      the new document's tokens in-process; and a mismatch test that aborts.
- [ ] Reveal is untouched. Proved by: `test_reveal_authorize_first.py`
      unchanged and green, and a test that the reveal route's key provider is
      the in-process one whatever the driver.

## 5. Docs, in the same PR

- [ ] `docs/how-to/key-service.md` (the cutover order, the flip waiting for
      reveal, rollback with `back`, the manifest list),
      `docs/reference/key-service-api.md` (seal as used by wordsworth),
      `docs/reference/architecture.md`, `docs/how-to/deleting-documents.md`,
      `docs/how-to/originals-encryption.md`, `docs/how-to/pdf-redaction.md`
      (the box map), `docs/reference/cli.md` (`back`, the backfill's exit 2).
      Proved by: the CI docs check.
