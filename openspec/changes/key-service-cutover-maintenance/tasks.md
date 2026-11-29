# Tasks

## Build in two parts

The first builder run failed at 215 turns and $14.88 (#576): tasks 1-3 were
done and the rest was cut off, so the change is too big for one build. It is
now two builds, in this order:

- **Part 1: §1-§3** (state and command, the HTTP gate, writers outside a
  route). Built on branch
  `habitat/builder/key-service-cutover-maintenance-20261129-111955-27607`.
- **Part 2: §0 and §4-§5** (check of part 1, docs, roadmap). It **builds on
  that branch**, not on `main`: start from it and add to it. Do not redo §1-§3.

A part-2 builder does not tick a §1-§3 box on the word of the failed run. §0
proves each by running its named test.

## 0. Part 2 starts here: check part 1 on the branch

- [ ] Check out the part-1 branch and run every test named in §1-§3
      (`tests/test_maintenance_mode.py`, `tests/test_maintenance_routes.py`,
      `tests/test_route_inventory_paused.py`, `tests/test_route_inventory.py`,
      `tests/test_maintenance_writers.py`, the `/ingest` body-unread test next
      to `tests/test_ingest_gate.py`, the two-replica test and the reads-stay-up
      tests). Proved by: the pytest output shows each of them passed and none
      skipped. A named test that is missing or fails is written or fixed
      first, within §1-§3 as written, and is then ticked there with its proof.

Nothing here touches the seam's interface, the switch or the drop, and
nothing turns maintenance on for a migration. Every name, signature, status and path below is
decided in `design.md`. Every new module stays at or under 200 lines
(AGENTS.md). Split a test module before it passes 200 lines too. Database tests need a live Postgres: point
`WORDSWORTH_TEST_DATABASE_URL` at one when Docker cannot run containers, and
check that none of the tests named here skipped.

## 1. State and command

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
      and that `on` without `--actor` raises `SystemExit(2)` and writes
      nothing.

## 2. The HTTP gate

- [ ] `read_gate.MaintenanceGate`, `read_gate.declares_maintenance`, and
      `gate_of` skipping the maintenance gate, as in `design.md` "How the HTTP
      gate works". The gate is declared last on exactly the 17 routes of
      "What pauses", each registered with `route_class_override=GateFirst`,
      rewritten to `add_api_route` as `design.md` says, plus the app-level
      `MaintenanceOn` handler. Proved by: `Row.paused` set on those 17 rows in
      `tests/route_rows.py`; `tests/test_route_inventory_paused.py` asserting
      `paused_mismatch` is empty for the real app, plus the two reach tests
      (gate removed from a paused route, gate added to an unpaused write)
      showing it is not; and the existing `tests/test_route_inventory.py`
      (registration count included) still green.
- [ ] Each paused route refuses with 503, `Retry-After: 60` and the detail
      naming maintenance, and nothing is written. Proved by: a test per route
      in `tests/test_maintenance_routes.py` that the row counts of `documents`,
      `audit_records`, `pii_mappings`, `document_pseudonyms`, `document_keys`,
      `grants`, `roles` and `group_roles` are unchanged after the request.
- [ ] The refusal comes before the body is read. Proved by: a test next to
      `tests/test_ingest_gate.py`, using its technique, that an `/ingest`
      upload in maintenance gets the 503 with its body unread.
- [ ] Every replica follows without a restart. Proved by: a test with two
      `create_app` instances on one database: after `switch_on` both answer
      `POST /grants` with the maintenance 503, and after `switch_off` neither
      answers 503 (whatever the grant route itself then decides).
- [ ] Reads stay up. Proved by: tests that in maintenance `GET /search`,
      `GET /console` and `GET /console/roles` answer as with maintenance off,
      and that `POST /documents/{id}/reveal` decides as before
      (`tests/test_reveal_authorize_first.py` stays green).

## 3. Writers outside a route

- [ ] `maintenance.refuse_if_on_factory` is called at the points in the table
      of `design.md` "Writers outside a route" (`reprocess.py`,
      `backfill_pseudonyms.py`, `ingest_corpus.py`, `ingest_manifest.py`,
      `delete_cli.py`, `seal_originals.py`), outside any per-item
      `try`/`except`. Each CLI `main` turns `MaintenanceOn` into the message on
      stderr and exit 75. Proved by: one test per writer, in
      `tests/test_maintenance_writers.py`, calling it at its start-of-run check
      point with maintenance on: it raises (or, for a CLI `main`, exits 75)
      before any write, the same row counts as §2 are unchanged and, for
      `seal_originals`, so is the object store; and a `--dry-run` of
      `wordsworth-delete` still reports.

## 4. Docs (code without docs fails CI) — part 2

- [ ] `docs/reference/architecture.md`: maintenance mode (state from the
      key-lifecycle stream, the 17 routes, the writers outside a route).
- [ ] `docs/how-to/key-service.md`: maintenance mode for the cutover (what
      pauses, what stays up, how a script switches it).
- [ ] `docs/reference/cli.md`: a `wordsworth-maintenance` section (on, off,
      status, `--actor`, the JSON line), and exit 75 in maintenance for
      `wordsworth-ingest` (also with `--manifest`), `wordsworth-delete`,
      `wordsworth-backfill-pseudonyms` and `wordsworth-seal-originals`.
- [ ] `docs/reference/ingest.md`, `docs/how-to/grants.md` and
      `docs/how-to/deleting-documents.md`: the 503 in maintenance, before the
      body is read.

## 5. Roadmap — part 2

- [ ] In `docs/reference/roadmap.yml`, the open item "wordsworth cut over to
      the key service, verified" says maintenance mode is built, with the
      build PR as evidence; the item stays `open`. Proved by: the file parses
      as YAML and the item's status is still `open`.
