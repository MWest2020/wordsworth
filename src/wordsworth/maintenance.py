# SPDX-License-Identifier: MIT
"""Maintenance mode: state and the shared check (key-service-cutover-maintenance).

The switch's migration (`key-service-cutover-switch`) copies key state into
the key service and verifies the copy. Any write of that state during the
copy makes the copy inconsistent, so there is a mode that pauses those writes
while reads stay up. This module builds the state and the shared check; the
HTTP gate (`wordsworth.read_gate_maintenance`) calls `refuse_if_on` and maps
`MaintenanceOn` to a 503 with `Retry-After: 60`.
The command-line writers (`reprocess.py`, `backfill_pseudonyms.py`,
`ingest_corpus.py`, `ingest_manifest.py`, `delete_cli.py`, `seal_originals.py`)
call `refuse_if_on_factory` instead, since they hold a session factory.

The state is the latest `maintenance_entered`/`maintenance_left` event in
`key_lifecycle_events`, read fresh on every call, with no cache -- so every
replica follows without a restart. Off by default. No new table, column or
migration: entering and leaving are document-less facts, the same kind the
key-lifecycle stream already holds (`key_audit.py`'s rotation, grant and role
events). The two action names live here, not in `key_audit.py`, which is at
199 lines against AGENTS.md's 200-line cap.
"""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import key_audit_pg
from .models import KeyLifecycleEvent

ENTERED_ACTION = "maintenance_entered"
LEFT_ACTION = "maintenance_left"

#: The key-lifecycle chain's own lock (`key_audit_pg._LOCK_KEY`). Taken here
#: too, before the read, so two concurrent `switch_on`s serialise on the
#: check-then-append and only one of them writes an event -- `append` itself
#: only locks around its own write, which is too late to make the pair atomic.
_LOCK_KEY = 4772


class MaintenanceOn(Exception):
    """Raised by `refuse_if_on` when maintenance mode is on."""

    def __init__(self) -> None:
        super().__init__("maintenance: writes are paused, retry later")


def is_on(session: Session) -> bool:
    """Whether maintenance mode is currently on, read fresh -- no cache."""
    action = session.execute(
        select(KeyLifecycleEvent.action)
        .where(KeyLifecycleEvent.action.in_((ENTERED_ACTION, LEFT_ACTION)))
        .order_by(KeyLifecycleEvent.seq.desc())
        .limit(1)
    ).scalars().first()
    return action == ENTERED_ACTION


def switch_on(session: Session, *, actor: str) -> bool:
    """Turn maintenance mode on. Returns whether an event was written."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    if is_on(session):
        return False
    key_audit_pg.append(session, action=ENTERED_ACTION, actor=actor, payload={})
    return True


def switch_off(session: Session, *, actor: str) -> bool:
    """Turn maintenance mode off. Returns whether an event was written."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    if not is_on(session):
        return False
    key_audit_pg.append(session, action=LEFT_ACTION, actor=actor, payload={})
    return True


def refuse_if_on(session: Session) -> None:
    """Raise `MaintenanceOn` when maintenance mode is on; return when off.

    The HTTP gate (`wordsworth.read_gate_maintenance.MaintenanceGate`) calls
    this and maps `MaintenanceOn` to 503 with `Retry-After: 60`; a later
    change does the same from a command, with exit 75.
    """
    if is_on(session):
        raise MaintenanceOn()


def refuse_if_on_factory(session_factory) -> None:
    """Open a short session and call `refuse_if_on`.

    A helper over a factory exists because most writers hold a session
    factory, not a session.
    """
    with session_factory() as session:
        refuse_if_on(session)
