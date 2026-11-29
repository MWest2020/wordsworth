# SPDX-License-Identifier: MIT
"""`wordsworth-maintenance` -- the CLI half of maintenance mode.

Drives `wordsworth.maintenance_cli.main` itself, with a real database behind
it: `on` then `status` then `off` print the JSON line the design promises, a
repeated `on` writes no second event, and `on` without `--actor` is a usage
error that writes nothing.
"""
from __future__ import annotations

import json

import pytest

from wordsworth import key_audit_pg
from wordsworth.maintenance_cli import main


def test_on_then_status_then_off(session_factory, capsys):
    code = main(["on", "--actor", "mark"], session_factory=session_factory)
    assert code == 0
    on_report = json.loads(capsys.readouterr().out)
    assert on_report["maintenance"] == "on"
    assert on_report["actor"] == "mark"
    assert on_report["wrote"] is True
    assert on_report["since"] is not None

    code = main(["status"], session_factory=session_factory)
    assert code == 0
    status_report = json.loads(capsys.readouterr().out)
    assert status_report == {"maintenance": "on", "since": on_report["since"],
                             "actor": "mark"}

    code = main(["off", "--actor", "mark"], session_factory=session_factory)
    assert code == 0
    off_report = json.loads(capsys.readouterr().out)
    assert off_report["maintenance"] == "off"
    assert off_report["wrote"] is True

    code = main(["status"], session_factory=session_factory)
    assert code == 0
    status_report = json.loads(capsys.readouterr().out)
    assert status_report == {"maintenance": "off", "since": off_report["since"],
                             "actor": "mark"}


def test_status_on_a_fresh_database_is_off(session_factory, capsys):
    code = main(["status"], session_factory=session_factory)
    assert code == 0
    assert json.loads(capsys.readouterr().out) == {
        "maintenance": "off", "since": None, "actor": None}


def test_a_repeated_on_exits_0_and_writes_no_second_event(session_factory, capsys):
    main(["on", "--actor", "mark"], session_factory=session_factory)
    capsys.readouterr()

    code = main(["on", "--actor", "someone-else"], session_factory=session_factory)
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["wrote"] is False
    assert report["actor"] == "mark"

    with session_factory() as s:
        events = key_audit_pg.PostgresKeyLifecycleAudit(s).events()
    assert len(events) == 1


def test_a_repeated_off_exits_0_and_writes_no_second_event(session_factory, capsys):
    capsys.readouterr()

    code = main(["off", "--actor", "mark"], session_factory=session_factory)
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["wrote"] is False

    with session_factory() as s:
        assert key_audit_pg.PostgresKeyLifecycleAudit(s).events() == []


def test_on_without_actor_raises_systemexit_2_and_writes_nothing(session_factory):
    with pytest.raises(SystemExit) as exc_info:
        main(["on"], session_factory=session_factory)
    assert exc_info.value.code == 2

    with session_factory() as s:
        assert key_audit_pg.PostgresKeyLifecycleAudit(s).events() == []
