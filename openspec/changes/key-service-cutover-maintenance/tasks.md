# Tasks

This change is §1 only: the state and the command. It starts from `main`.
The HTTP gate and the writers outside a route are not in it. Every name,
signature and path below is decided in `design.md`. Every new module stays at
or under 200 lines (AGENTS.md); `key_audit.py` is at 199, so do not touch it.
Database tests need a live Postgres: point `WORDSWORTH_TEST_DATABASE_URL` at
a private database when Docker cannot run containers, and check that none of
the tests named here skipped.

## 1. State and command

- [x] `src/wordsworth/maintenance.py`: `is_on`, `switch_on`, `switch_off`,
      `refuse_if_on`, `MaintenanceOn`, and the two action constants
      (`maintenance_entered`, `maintenance_left`), defined in this module and
      not in `key_audit.py`. The state is derived from `key_lifecycle_events`
      as in `design.md` "State"; `switch_on` and `switch_off` take lock 4772,
      read the state, and append with `key_audit_pg.append` only if it
      changes. Proved by tests in `tests/test_maintenance_mode.py`: a fresh
      database is off; `switch_on` then `is_on` is true and one event with
      payload `{}` and the actor exists; a second `switch_on` writes no event;
      `switch_off` restores off; `refuse_if_on` raises `MaintenanceOn` when on
      and returns when off; `key_audit_pg.verify_chain` passes after both.
- [x] `src/wordsworth/maintenance_cli.py` and the entry point
      `wordsworth-maintenance` in `pyproject.toml`, as in `design.md` "The
      command". Proved by tests (in `tests/test_maintenance_cli.py`) of
      `main(["on", "--actor", "x"])`, `main(["status"])` (the JSON line, off
      and on) and `main(["off", "--actor", "x"])`, with a `session_factory`;
      that a repeated `on` exits 0 and writes no second event; and that `on`
      without `--actor` raises `SystemExit(2)` and writes nothing.
- [x] Both modules and both test files at or under 200 lines. Proved by
      `wc -l` on them, and `uv run ruff check src/ tests/` is clean.

## 2. Docs (code without docs fails CI)

- [x] `docs/reference/cli.md`: a `## wordsworth-maintenance` section next to
      `wordsworth-delete` (on, off, status, `--actor`, the JSON line, a
      repeated `on`/`off` writes nothing, exit 2 on a usage error), and a line
      that it only records the state: nothing refuses writes yet. Proved by:
      `grep -n "wordsworth-maintenance" docs/reference/cli.md` finds the
      section, and the sample JSON line matches the output of the `status`
      test.
