# Tasks

The remainder of `key-service-cutover-seam`; every name and decision is in its
`design.md`. Start from the builder's branch
`habitat/builder/key-service-cutover-seam-20261129-094620-747`. New modules stay
at or under 200 lines (AGENTS.md). Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at a private database and check that none of the
tests named here skipped.

## 1. Check the branch

- [ ] Compare the branch with the builder's summary (interface, drivers,
      config, maintenance state and command done; 13 of 17 routes gated).
      Then run `tests/test_route_inventory.py`, the API and console suites and
      `uv run ruff check src/ tests/`, none of which ran after the `api.py`
      rewrite. Proved by: those runs green, or each failure fixed before §2.

## 2. Finish the HTTP gate

- [ ] Gate the 4 console role writes (`/console/roles`, `/console/roles/switch`,
      `/console/group-roles`, `/console/group-roles/delete`): `maintenance`
      parameter on `console.build_router` and `console_roles.mount`, declared
      last, `add_api_route` with `route_class_override=GateFirst`. Proved by:
      `paused_mismatch` empty for the real app (next task).
- [ ] `tests/test_route_inventory_paused.py`: `paused_mismatch` is empty for
      the real app, plus the two reach tests (gate removed from a paused route,
      gate added to an unpaused write, each non-empty). `tests/test_route_inventory.py`
      stays green, registration count included.
- [ ] `tests/test_maintenance_routes.py`: each of the 17 routes answers 503,
      `Retry-After: 60` and the detail naming maintenance, and the row counts of
      `documents`, `audit_records`, `pii_mappings`, `document_pseudonyms`,
      `document_keys`, `grants`, `roles` and `group_roles` are unchanged.
- [ ] A test next to `tests/test_ingest_gate.py`, using its technique: an
      `/ingest` upload in maintenance gets the 503 with its body unread.
- [ ] A test with two `create_app` instances on one database: after
      `switch_on` both answer `POST /grants` with the maintenance 503, and after
      `switch_off` neither does.
- [ ] Tests that in maintenance `GET /search`, `GET /console` and
      `GET /console/roles` answer as with maintenance off, and
      `tests/test_reveal_authorize_first.py` stays green.

## 3. Writers outside a route

- [ ] `maintenance.refuse_if_on_factory` called at the points of the seam's
      table (`reprocess.py`, `backfill_pseudonyms.py`, `ingest_corpus.py`,
      `ingest_manifest.py`, `delete_cli.py`, `seal_originals.py`), outside any
      per-item `try`/`except`; each CLI `main` turns `MaintenanceOn` into the
      stderr message and exit 75. Proved by: one test per writer in
      `tests/test_maintenance_writers.py` with maintenance on: it raises (or
      the `main` exits 75) before any write, the row counts of §2 are unchanged
      and, for `seal_originals`, so is the object store; and a `--dry-run` of
      `wordsworth-delete` still reports.

## 4. Docs (code without docs fails CI)

- [ ] `docs/how-to/key-service.md`: wordsworth's side (the four
      `WORDSWORTH_KEY_*` variables, the token as a SOPS+age/OpenBao secret,
      `service` refused until the switch), the transaction difference, and the
      list of what the contract does not compare.
- [ ] `docs/reference/architecture.md`: the seam (three operations, why not
      `KeyProvider` / `MappingStore`, the transaction contract) and maintenance
      mode (state from the key-lifecycle stream, the 17 routes).
- [ ] `docs/reference/cli.md`: a `wordsworth-maintenance` section (on, off,
      status, `--actor`, the JSON line) and exit 75 in maintenance for
      `wordsworth-ingest` (also `--manifest`), `wordsworth-delete`,
      `wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals`.
- [ ] `docs/reference/ingest.md`, `docs/how-to/grants.md` and
      `docs/how-to/deleting-documents.md`: the 503 in maintenance, before the
      body is read.
- Proved by: the docs-check in CI passes, and each file above names the
  behaviour of its task.

## 5. Roadmap and the seam's checklist

- [ ] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified" says the seam is built, with the build PR as
      evidence; the item stays `open`. Proved by: the file parses as YAML and
      its status is still `open`.
- [ ] Tick the seam's `tasks.md` items this build and the earlier one finished.
      Proved by: no unticked item is left that the code and tests do not show
      as undone.
