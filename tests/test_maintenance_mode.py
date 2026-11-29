# SPDX-License-Identifier: MIT
"""Maintenance mode's state and command (key-service-cutover-maintenance).

Off by default; `switch_on`/`switch_off` are idempotent (a second call in
the same state writes no event); the state is one entering/leaving event in
the key-lifecycle stream, whose chain still verifies.
"""
from __future__ import annotations

import json

from wordsworth import key_audit_pg, maintenance
from wordsworth.maintenance_cli import main


def test_a_fresh_database_is_off_and_accepts_writes(session):
    assert maintenance.is_on(session) is False
    maintenance.refuse_if_on(session)  # does not raise


def test_switch_on_then_is_on_is_true_with_one_event(session):
    maintenance.switch_on(session, actor="mark")
    session.commit()

    assert maintenance.is_on(session) is True
    events = [e for e in key_audit_pg.PostgresKeyLifecycleAudit(session).events()
             if e["action"] == maintenance.MAINTENANCE_ENTERED_ACTION]
    assert len(events) == 1
    assert events[0]["actor"] == "mark"
    assert {k: v for k, v in events[0].items()
           if k not in ("ts", "stage", "action", "actor")} == {}


def test_a_second_switch_on_writes_no_event(session):
    maintenance.switch_on(session, actor="mark")
    maintenance.switch_on(session, actor="mark")
    session.commit()

    events = [e for e in key_audit_pg.PostgresKeyLifecycleAudit(session).events()
             if e["action"] == maintenance.MAINTENANCE_ENTERED_ACTION]
    assert len(events) == 1


def test_switch_off_restores_off(session):
    maintenance.switch_on(session, actor="mark")
    maintenance.switch_off(session, actor="mark")
    session.commit()

    assert maintenance.is_on(session) is False
    maintenance.refuse_if_on(session)  # does not raise


def test_refuse_if_on_raises_while_on(session):
    import pytest

    maintenance.switch_on(session, actor="mark")
    session.commit()
    with pytest.raises(maintenance.MaintenanceOn):
        maintenance.refuse_if_on(session)


def test_the_chain_verifies_after_on_and_off(session):
    maintenance.switch_on(session, actor="mark")
    maintenance.switch_off(session, actor="mark")
    session.commit()

    assert key_audit_pg.verify_chain(session) == (True, None)


def test_refuse_if_on_factory_opens_its_own_session(session_factory):
    with session_factory() as s:
        maintenance.switch_on(s, actor="mark")
        s.commit()

    import pytest

    with pytest.raises(maintenance.MaintenanceOn):
        maintenance.refuse_if_on_factory(session_factory)


def test_cli_on_then_status_then_off(session_factory, capsys):
    code = main(["on", "--actor", "x"], session_factory=session_factory)
    assert code == 0

    code = main(["status"], session_factory=session_factory)
    assert code == 0
    status = json.loads(capsys.readouterr().out)
    assert status["maintenance"] == "on"
    assert status["actor"] == "x"
    assert status["since"] is not None

    code = main(["off", "--actor", "x"], session_factory=session_factory)
    assert code == 0
    capsys.readouterr()

    code = main(["status"], session_factory=session_factory)
    assert code == 0
    status = json.loads(capsys.readouterr().out)
    assert status["maintenance"] == "off"
    assert status["since"] is None
    assert status["actor"] is None


def test_cli_on_without_actor_exits_2_and_writes_nothing(session_factory):
    import pytest

    with pytest.raises(SystemExit) as exc:
        main(["on"], session_factory=session_factory)
    assert exc.value.code == 2

    with session_factory() as s:
        assert maintenance.is_on(s) is False
