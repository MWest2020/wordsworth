# Tasks

**Hard precondition.** This change builds only after
`key-service-cutover-maintenance` (#576) has been built and merged, because
`src/wordsworth/maintenance.py` (`is_on`, `refuse_if_on`, `MaintenanceOn`)
comes from that change. If `maintenance.py` is not on `main`, stop: do not
write that module here. Every name, status and path is in `design.md`. Every
new module stays at or under 200 lines (AGENTS.md). Database tests need a live
Postgres: point `WORDSWORTH_TEST_DATABASE_URL` at a private one when Docker
cannot run containers, and check that none of the tests named here skipped.

**Fallback split if the budget runs out again:** first §1, the three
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
      inside a route gives the same 503.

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
      test in `tests/test_maintenance_routes.py` over the (method, path) of the
      17 rows (taken from the `paused` rows of `tests/route_rows.py`), each sent
      with an empty body: the gate refuses before validation, so each answers
      503, and the row counts of `documents`, `audit_records`, `pii_mappings`,
      `document_pseudonyms`, `document_keys`, `grants`, `roles` and
      `group_roles` are unchanged. No bespoke per-route requests.
- [ ] Order. Proved by: tests that `/ingest`, `/reprocess` and
      `/datasets/pseudonymize` give the 403 of their caller-right gate before
      the 503, and that a route checked in its body gives the 503 first.

## 3. Before the body, across replicas, reads up

- [ ] The refusal comes before the body is read. Proved by: a test next to
      `tests/test_ingest_gate.py`, using its technique, that an `/ingest`
      upload in maintenance gets the 503 with its body unread.
- [ ] Replicas follow without a restart. Proved by: a test with two
      `create_app` instances on one database: after `switch_on` both answer
      `POST /grants` with the maintenance 503, and after `switch_off` neither
      does.
- [ ] Reads stay up. Proved by: tests that in maintenance `GET /search`,
      `GET /console` and `GET /console/roles` answer as with maintenance off and
      that `POST /documents/{id}/reveal` decides as before
      (`tests/test_reveal_authorize_first.py` stays green).

## 4. Docs (code without docs fails CI)

- [ ] `docs/reference/architecture.md`: a maintenance section (the gate, the 17
      routes, the order, the 503 before the body, reads up, replicas
      following). Proved by: the section exists and CI's docs check is green.
