# SPDX-License-Identifier: MIT
"""Maintenance mode: pause writes of key state while a migration copies it
(key-service-cutover-maintenance, split from `key-service-cutover-seam`).

The switch's migration (`key-service-cutover-switch`) copies key state into
the key service and verifies the copy. Any write of that state during the
copy makes the copy inconsistent, so this module gives the one shared check
every writer calls, `refuse_if_on`, and the two functions that flip the
state, `switch_on`/`switch_off`.

**State: derived from the key-lifecycle stream, not cached.** The state is
the latest `maintenance_entered`/`maintenance_left` event in
`key_lifecycle_events` (key-audit-in-postgres); no event means off. This is
the same append-only trail every other key-lifecycle fact already uses --
no new table, no column, no migration -- and reading it on every check,
without a cache, is what makes every replica follow a switch without a
restart.
"""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import key_audit_pg
from .models import KeyLifecycleEvent

#: Not `key_audit.py` (already at 199 lines): these two names belong next to
#: the functions that use them.
MAINTENANCE_ENTERED_ACTION = "maintenance_entered"
MAINTENANCE_LEFT_ACTION = "maintenance_left"

_ACTIONS = (MAINTENANCE_ENTERED_ACTION, MAINTENANCE_LEFT_ACTION)

#: The key-lifecycle chain lock (`key_audit_pg.append`, 4772): taking it here
#: first makes switch_on/switch_off's check-then-append atomic, so two
#: concurrent `on`s write one event, not two.
_LOCK_KEY = 4772


class MaintenanceOn(Exception):
    """Raised by `refuse_if_on` while maintenance mode is on."""

    def __init__(self) -> None:
        super().__init__("maintenance: writes are paused, retry later")


def is_on(session: Session) -> bool:
    """Read-without-a-cache: the latest entering/leaving event decides."""
    action = session.execute(
        select(KeyLifecycleEvent.action)
        .where(KeyLifecycleEvent.action.in_(_ACTIONS))
        .order_by(KeyLifecycleEvent.seq.desc())
        .limit(1)
    ).scalars().first()
    return action == MAINTENANCE_ENTERED_ACTION


def refuse_if_on(session: Session) -> None:
    """The one shared check. Raises `MaintenanceOn`; writes nothing either way."""
    if is_on(session):
        raise MaintenanceOn()


def refuse_if_on_factory(session_factory) -> None:
    """Same check, for a writer that holds a session factory, not a session."""
    with session_factory() as session:
        refuse_if_on(session)


def switch_on(session: Session, *, actor: str) -> None:
    """Enter maintenance. A second `switch_on` while already on writes no
    event. The caller commits (as every other key-lifecycle write does)."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    if not is_on(session):
        key_audit_pg.append(session, action=MAINTENANCE_ENTERED_ACTION,
                            actor=actor, payload={})


def switch_off(session: Session, *, actor: str) -> None:
    """Leave maintenance. Already off writes no event."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    if is_on(session):
        key_audit_pg.append(session, action=MAINTENANCE_LEFT_ACTION,
                            actor=actor, payload={})
