# Tasks

**Order, hard.** Builds only after `key-service-cutover-maintenance-gate` is
merged. Check first: `test -f src/wordsworth/read_gate_maintenance.py` and
`grep -n "paused" tests/route_rows.py` both succeed. If not, stop and report
blocked; do not build the gate here.

Every name and path is in `design.md`. Every module, test modules included,
stays at or under 200 lines (AGENTS.md); `api.py`, `console.py` and
`tests/test_grant_api.py` (211 lines) are already over and are not split
here. Database tests need a live Postgres:
point `WORDSWORTH_TEST_DATABASE_URL` at a private one (`postgresql+psycopg://`
scheme, see AGENTS.md) when Docker cannot run containers, and check that none
of the tests named here skipped. Run the whole suite at the end.

**Test app.** As in the gate change:
`inventory_app.full_app(session_factory=session_factory)` with the conftest
`session_factory` fixture, maintenance on via `maintenance.switch_on(session,
actor="test")` and `session.commit()`. For reads, the seeded world of
`tests/read_gate_world.py` (`make_world(database_url)` as a module fixture,
`send(client, world, method, path, label)`), as `tests/test_read_gate_writes.py`
uses it.


**No scratch files.** Verify with tests, not with ad-hoc scripts left in the
tree: before finishing, `git status --porcelain` shows only the files this
change names plus its new tests. A stray debug script (the third build of
`key-service-cutover-maintenance-gate` committed `.scratch_gate_check.py`)
is out of scope and fails the reviewer.

## 1. The 14 routes

- [ ] The gate declared last, with `route_class_override=GateFirst`, on the
      ten `api.py` routes and the four console role writes of `design.md`,
      with the `maintenance` keyword on `console.build_router` and
      `console_roles.mount`. Proved by: `Row.paused=True` on those 14 rows in
      `tests/route_rows.py` (17 in all), the existing assertion in
      `tests/test_route_inventory_paused.py` that `paused_mismatch` is empty
      for the real app, its row count updated from 3 to 17; and
      `tests/test_route_inventory.py` (registration count included) green.
- [ ] Each paused route refuses and writes nothing. Proved by: one
      parametrised test in a new `tests/test_maintenance_paused_routes.py`
      over the (method, path) of every `paused` row of `tests/route_rows.py`
      (derive the list from the rows, do not retype it), with placeholders
      substituted by `inventory_app.VALID_ID` (`_PLACEHOLDER`), an empty body,
      and the key `klezer` for `/ingest` and `/reprocess`, `kuitgever` for
      `/datasets/pseudonymize`, `kderde` for the other 14. With maintenance on
      each answers 503 with `Retry-After: 60` and the detail naming
      maintenance, and the row counts of `documents`, `audit_records`,
      `pii_mappings`, `document_pseudonyms`, `document_keys`, `grants`,
      `roles` and `group_roles` are unchanged.
- [ ] Order. Proved by: in the same file, a test that with maintenance on
      `kderde` (on no list, no right) gets 503, not 403, on `POST /grants` and
      `DELETE /documents/{document_id}`.
- [ ] Without a session factory nothing changes. Proved by: the existing
      tests that build the console or the app without a database stay green
      (whole suite).

## 2. Reads stay up

- [ ] Proved by: tests in a new `tests/test_maintenance_reads_up.py`, on the
      seeded world, that with maintenance on `GET /search` (as `lezer`),
      `GET /console` and `GET /console/roles` (as `uitgever`), and
      `POST /documents/{document_id}/reveal` with JSON
      `{"grant_id": world.grant_id}` (with `world.doc_id`, as `mark`, the
      seeded grant's recipient: build that client with
      `world.client(api_keys={**KEYS, "kmark": "mark"})`, `KEYS` from
      `read_gate_world`) answer with the same status as with maintenance off,
      and none answers 503.
      Switch maintenance off again at the end of the module so the shared
      world is left as found.

## 3. Existing tests with stand-in sessions

- [ ] The stand-ins named in `design.md` "Existing tests with stand-in
      sessions" answer `execute`. Proved by: those test files green, and the
      whole suite green.

## 4. Docs (code without docs fails CI)

- [ ] `docs/reference/architecture.md`: the `## Maintenance mode` section
      lists all 17 paused routes, what is not paused on purpose, and the order
      for routes checked in their body (`design.md` "Docs"). Proved by: the
      section names `POST /grants` and `/console/roles`, and CI's docs gates
      are green.
