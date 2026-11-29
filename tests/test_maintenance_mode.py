# SPDX-License-Identifier: MIT
"""Maintenance mode's state and shared check (key-service-cutover-maintenance).

Nothing calls `refuse_if_on` outside these tests yet -- this change builds the
state and the command only, so it refuses no write in production.
"""
from __future__ import annotations

import pytest

from wordsworth import key_audit_pg, maintenance


def test_a_fresh_database_is_off(session):
    assert maintenance.is_on(session) is False


def test_switch_on_then_is_on_is_true_with_one_event(session):
    wrote = maintenance.switch_on(session, actor="mark")
    session.commit()

    assert wrote is True
    assert maintenance.is_on(session) is True
    events = key_audit_pg.PostgresKeyLifecycleAudit(session).events()
    assert [(e["action"], e["actor"]) for e in events] == [
        (maintenance.ENTERED_ACTION, "mark")]
    assert {k: v for k, v in events[0].items()
           if k not in ("ts", "stage", "action", "actor")} == {}


def test_a_second_switch_on_writes_no_event(session):
    maintenance.switch_on(session, actor="mark")
    session.commit()

    wrote = maintenance.switch_on(session, actor="someone-else")
    session.commit()

    assert wrote is False
    events = key_audit_pg.PostgresKeyLifecycleAudit(session).events()
    assert len(events) == 1
    assert events[0]["actor"] == "mark"


def test_switch_off_restores_off(session):
    maintenance.switch_on(session, actor="mark")
    session.commit()

    wrote = maintenance.switch_off(session, actor="mark")
    session.commit()

    assert wrote is True
    assert maintenance.is_on(session) is False
    events = key_audit_pg.PostgresKeyLifecycleAudit(session).events()
    assert [e["action"] for e in events] == [
        maintenance.ENTERED_ACTION, maintenance.LEFT_ACTION]


def test_a_second_switch_off_writes_no_event(session):
    maintenance.switch_off(session, actor="mark")
    session.commit()

    wrote = maintenance.switch_off(session, actor="mark")
    session.commit()

    assert wrote is False
    assert key_audit_pg.PostgresKeyLifecycleAudit(session).events() == []


def test_refuse_if_on_raises_when_on_and_returns_when_off(session):
    maintenance.refuse_if_on(session)  # off: returns, does not raise

    maintenance.switch_on(session, actor="mark")
    session.commit()
    with pytest.raises(maintenance.MaintenanceOn):
        maintenance.refuse_if_on(session)


def test_chain_verification_passes_after_on_and_off(session):
    maintenance.switch_on(session, actor="mark")
    session.commit()
    maintenance.switch_off(session, actor="mark")
    session.commit()

    assert key_audit_pg.verify_chain(session) == (True, None)
