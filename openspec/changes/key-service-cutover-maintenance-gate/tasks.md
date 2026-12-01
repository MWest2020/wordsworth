# Tasks

**Precondition, met.** `key-service-cutover-maintenance` (#576) is merged
(PR #590): `src/wordsworth/maintenance.py` (`is_on`, `switch_on`,
`switch_off`, `refuse_if_on`, `MaintenanceOn`) is on `main`. Do not write or
restructure that module here; §4 only rewords docstrings. Every name, status
and path is in `design.md`, which is self-contained. This change pauses
**three** routes; do not touch the other 14 (they are
`key-service-cutover-maintenance-gate-routes`). Every module, test modules
included, stays at or under 200 lines (AGENTS.md). Database tests need a live
Postgres: point `WORDSWORTH_TEST_DATABASE_URL` at a private one
(`postgresql+psycopg://` scheme, see AGENTS.md) when Docker cannot run
containers, and check that none of the tests named here skipped. Run the whole
suite at the end, not only the new files.

**Test app.** The behaviour tests use
`inventory_app.full_app(session_factory=session_factory)`, with the conftest
`session_factory` fixture (a real, empty Postgres database) and the stand-ins
`full_app` already passes for every other backend. Turn maintenance on with
`maintenance.switch_on(session, actor="test")` and `session.commit()` on a
session from that factory. Callers, by API key (`inventory_app.KEYS`):
`klezer` (on the corpus-read list), `kuitgever` (grant issuer), `kderde` (on
no list). Send `POST /ingest` and `POST /reprocess` as `klezer`, and
`POST /datasets/pseudonymize` as `kuitgever`, so the caller-right gate passes
and the maintenance gate decides.


**No scratch files.** Verify with tests, not with ad-hoc scripts left in the
tree: before finishing, `git status --porcelain` shows only the files this
change names plus its new tests. A stray debug script (the third build of
`key-service-cutover-maintenance-gate` committed `.scratch_gate_check.py`)
is out of scope and fails the reviewer.

## 1. The gate

- [x] `MaintenanceGate` and `declares_maintenance` in
      `src/wordsworth/read_gate_maintenance.py`, re-exported from `read_gate`
      through its module-level `__getattr__` (`design.md` "The import
      cycle"). Proved by: tests in `tests/test_maintenance_routes.py` that
      `read_gate.MaintenanceGate is read_gate_maintenance.MaintenanceGate`
      (likewise `declares_maintenance`), and that importing
      `wordsworth.read_gate_maintenance` first in a fresh interpreter works
      (`subprocess.run([sys.executable, "-c", "import
      wordsworth.read_gate_maintenance"], check=True)`); `wc -l` of both
      modules at or under 200.
- [x] `gate_of` skipping the gate by name, the `session_factory` keyword of
      `build`, the `Gates.maintenance` field, and the app-level handler spelled
      `@app.exception_handler(maintenance.MaintenanceOn)`. Proved by: tests in
      `tests/test_maintenance_routes.py` that, with maintenance on, each of the
      three routes (callers as above, empty body) answers 503 with
      `Retry-After: 60` and the detail naming maintenance; that with
      maintenance off `POST /reprocess` as `klezer` with JSON `{}` answers 200
      (an empty database has nothing to reprocess; this proves the gate lets
      the request through and takes no query parameter); and
      that a `MaintenanceOn` raised inside a scratch route added to that app
      gives the same 503.

## 2. The three upload routes

- [x] The gate declared last, with `route_class_override=GateFirst`, on
      `POST /ingest`, `POST /reprocess` and `POST /datasets/pseudonymize`, the
      last two rewritten to `app.router.add_api_route` (`design.md`
      "Registration"). Proved by: `Row.paused=True` on exactly those three rows
      in `tests/route_rows.py`, and `tests/test_route_inventory_paused.py`
      asserting `paused_mismatch(collect_routes(full_app()))` is empty and
      that exactly three rows carry `paused=True`.
- [x] The check bites. Proved by: the two reach tests of `design.md` "The
      inventory" in `tests/test_route_inventory_paused.py`, each giving a
      non-empty mismatch naming the route; and the existing
      `tests/test_route_inventory.py` (registration count included) and
      `tests/test_ingest_gate.py` still green.
- [x] Each paused route writes nothing. Proved by: in the 503 test of §1, the
      row counts of `documents`, `audit_records`, `pii_mappings`,
      `document_pseudonyms`, `document_keys`, `grants`, `roles` and
      `group_roles` are the same before and after.
- [x] Order. Proved by: a test in `tests/test_maintenance_routes.py` that with
      maintenance on, `kderde` (on no list) gets 403 on each of the three
      routes, not 503.
- [x] `tests/test_ingest_endpoint.py::_wired_app` passes
      `session_factory=inventory_app._FakeSession`, and
      `tests/test_read_gate_writes.py` moves `POST /reprocess` from the
      malformed-JSON 422 test to a 403 test (`design.md` "Existing tests with
      stand-in sessions"). Proved by: both files green.

## 3. Before the body, across replicas

In a new `tests/test_maintenance_reads.py`, so neither test file passes 200
lines.

- [x] The refusal comes before the body is read. Proved by: a test using the
      `forms_read` monkeypatch technique of `tests/test_ingest_gate.py`, on
      the test app above with maintenance on: a `klezer` upload to `/ingest`
      gets the 503 and `Request.form` was never called.
- [x] Replicas follow without a restart. Proved by: a test with two
      `full_app(session_factory=session_factory)` instances on one database:
      after `switch_on` both answer `POST /reprocess` (as `klezer`) with the
      503, and after `switch_off` neither does.

## 4. Docs and stale statements (code without docs fails CI)

- [x] `docs/reference/architecture.md`: the `## Maintenance mode` section of
      `design.md` "Docs and stale statements". Proved by: the section exists
      and CI's docs gates are green.
- [x] `docs/reference/cli.md`, section `wordsworth-maintenance`: the sentence
      "This change only records the state: nothing refuses a write yet."
      replaced by the literal sentence in `design.md`; nothing else in the
      section changes. Proved by: `grep -n "nothing refuses a write yet"
      docs/reference/cli.md` finds nothing, and `grep -n "the command-line
      writers do not refuse yet" docs/reference/cli.md` finds the new one.
- [x] `src/wordsworth/maintenance.py` and `src/wordsworth/maintenance_cli.py`:
      the docstrings no longer say nothing calls `refuse_if_on` or nothing
      refuses a write. Proved by: `grep -n -i "nothing calls\|nothing refuses"
      src/wordsworth/maintenance.py src/wordsworth/maintenance_cli.py` finds
      nothing, and `tests/test_maintenance_mode.py` and
      `tests/test_maintenance_cli.py` stay green.
