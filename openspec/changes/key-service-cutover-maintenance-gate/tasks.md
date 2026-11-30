# Tasks

**Precondition, met.** `key-service-cutover-maintenance` (#576) is merged
(PR #590): `src/wordsworth/maintenance.py` (`is_on`, `switch_on`,
`switch_off`, `refuse_if_on`, `MaintenanceOn`) is on `main`. Do not write or
restructure that module here; §4 only rewords two of its docstrings. Every
name, status and path is in `design.md`, which is self-contained. Every new
module, test modules included, stays at or under 200 lines (AGENTS.md); the
behaviour tests are split over two named files for that reason. Database tests
need a live Postgres: point `WORDSWORTH_TEST_DATABASE_URL` at a private one
(`postgresql+psycopg://` scheme, see AGENTS.md) when Docker cannot run
containers, and check that none of the tests named here skipped. Run the whole
suite at the end, not only the new files: every paused route now queries
`key_lifecycle_events`.

**Fallback split if a run runs out of budget again** (for whoever amends
the change afterwards; a builder builds the whole change): first §1, the three
caller-right routes (`/ingest`, `/reprocess`, `/datasets/pseudonymize`) and the
inventory plumbing; then the other 14 routes plus the docs (§4).

## 1. The gate

- [ ] `MaintenanceGate` and `declares_maintenance` in a new module
      `src/wordsworth/read_gate_maintenance.py`, both re-exported from
      `read_gate`, so `read_gate.MaintenanceGate` and
      `read_gate.declares_maintenance` stay the public names and `read_gate.py`
      stays under 200 lines without trimming unrelated prose. Proved by: a
      test that `read_gate.MaintenanceGate is
      read_gate_maintenance.MaintenanceGate` (likewise for
      `declares_maintenance`), and `wc -l` of both modules at or under 200.
- [ ] `gate_of` skipping the maintenance gate, the `session_factory` keyword of
      `build`, the `Gates.maintenance` field and the app-level `MaintenanceOn`
      handler. Proved by: tests in `tests/test_maintenance_routes.py` that an
      app with maintenance on answers a paused route with 503, `Retry-After:
      60` and the detail naming maintenance, and that a `MaintenanceOn` raised
      inside a scratch route gives the same 503.

## 2. The 17 routes

- [ ] The gate declared last, with `route_class_override=GateFirst`, on
      exactly the 17 routes of `design.md`, rewritten to `add_api_route`, with
      the `maintenance` parameter on `console.build_router` and
      `console_roles.mount`. Proved by: `Row.paused` set on those 17 rows in
      `tests/route_rows.py`, and `tests/test_route_inventory_paused.py`
      asserting `paused_mismatch` is empty for the real app.
- [ ] The check bites. Proved by: two reach tests in
      `tests/test_route_inventory_paused.py`, a scratch app with the gate
      removed from one paused route and one with it added to an unpaused write,
      each giving a non-empty mismatch; and the existing
      `tests/test_route_inventory.py` (registration count included) still green.
- [ ] Each paused route refuses and writes nothing. Proved by: one parametrised
      test in `tests/test_maintenance_routes.py` (reuse `tests/read_gate_world.py`:
      `make_world`, `World.client`, `World.snapshot`; substitute path
      placeholders with `inventory_app.VALID_ID` / `_PLACEHOLDER`) over the (method, path) of the
      17 rows (taken from the `paused` rows of `tests/route_rows.py`), each sent
      with an empty body: the gate refuses before validation, so each answers
      503, and the row counts of `documents`, `audit_records`, `pii_mappings`,
      `document_pseudonyms`, `document_keys`, `grants`, `roles` and
      `group_roles` are unchanged. No bespoke per-route requests.
- [ ] Order. Proved by: tests in `tests/test_maintenance_routes.py` that `/ingest`, `/reprocess` and
      `/datasets/pseudonymize` give the 403 of their caller-right gate before
      the 503 for a caller on no list, and that a route checked in its body
      (`POST /grants`) gives the 503 first for the same caller.

## 3. Before the body, across replicas, reads up

All three in a new `tests/test_maintenance_reads.py`, so neither behaviour
test file passes 200 lines.

- [ ] The refusal comes before the body is read. Proved by: a test using the
      `forms_read` monkeypatch technique of `tests/test_ingest_gate.py`, that an `/ingest`
      upload in maintenance gets the 503 with its body unread.
- [ ] Replicas follow without a restart. Proved by: a test with two
      `create_app` instances on one database: after `switch_on` both answer
      `POST /grants` with the maintenance 503, and after `switch_off` neither
      does.
- [ ] Reads stay up. Proved by: tests that in maintenance `GET /search`,
      `GET /console` and `GET /console/roles` answer as with maintenance off and
      that `POST /documents/{id}/reveal` decides as before
      (`tests/test_reveal_authorize_first.py` stays green).

## 4. Docs and stale statements (code without docs fails CI)

- [ ] `docs/reference/architecture.md`: a `## Maintenance mode` section after
      "The key-service seam" (the gate, the 17 routes and what is not paused,
      the order, the 503 before the body, reads up, replicas following, and one
      line that the writers outside a route follow in
      `key-service-cutover-maintenance-writers`). Proved by: the section exists
      and CI's docs gates are green.
- [ ] `docs/reference/cli.md`, section `wordsworth-maintenance`: the sentence
      "This change only records the state: nothing refuses a write yet."
      replaced as in `design.md` "Docs and stale statements"; nothing else in
      the section changes. Proved by: `grep -n "nothing refuses a write yet"
      docs/reference/cli.md` finds nothing, and the section names the 503.
- [ ] `src/wordsworth/maintenance.py`: the module docstring and the
      `refuse_if_on` docstring no longer say nothing calls it; they name the
      HTTP gate. Proved by: `grep -n "Nothing calls\|nothing calls"
      src/wordsworth/maintenance.py` finds nothing, and
      `tests/test_maintenance_mode.py` stays green.
