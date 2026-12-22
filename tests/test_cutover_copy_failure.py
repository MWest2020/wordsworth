# SPDX-License-Identifier: MIT
"""design.md "Tests": the refusals (maintenance off, target not empty) and
a failed check (exit 1, service tables empty, wordsworth unchanged)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from cutover_copy_support import LIVE_PSEUDONYM, build_sides, seed

from wordsworth import maintenance
from wordsworth.cutover_copy_cli import main
from wordsworth.cutover_copy_tables import table_counts
from wordsworth.models import AuditRecord, Document, KeyLifecycleEvent, PiiMapping
from wordsworth.keyservice.models import KnownDocument


def _sides(session_factory, keyservice_database_url, keyservice_session_factory):
    return build_sides(session_factory, keyservice_database_url, keyservice_session_factory)


def test_copy_with_maintenance_off_refuses_and_writes_nothing(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)

    assert main(["copy", "--actor", "mark"], sides=sides) == 2
    with sides.service_session_factory() as service:
        assert not any(table_counts(service).values())


def test_copy_refuses_when_a_service_table_is_not_empty(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    with sides.service_session_factory() as service:
        service.add(KnownDocument(id=uuid.uuid4(), domain="x",
                                  registered_at=datetime.now(timezone.utc)))
        service.commit()

    assert main(["copy", "--actor", "mark"], sides=sides) == 2
    with sides.service_session_factory() as service:
        assert table_counts(service)["known_documents"] == 1
        assert table_counts(service)["key_vault"] == 0


def test_rehearse_refuses_when_a_service_table_is_not_empty(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with sides.service_session_factory() as service:
        service.add(KnownDocument(id=uuid.uuid4(), domain="x",
                                  registered_at=datetime.now(timezone.utc)))
        service.commit()

    assert main(["rehearse", "--actor", "mark"], sides=sides) == 2


def test_failed_check_leaves_both_sides_unchanged(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        row = ws.query(PiiMapping).filter_by(pseudonym=LIVE_PSEUDONYM).one()
        row.key_id = "doesnotexist"
        ws.commit()
    with session_factory() as ws:
        before_documents = ws.query(Document).count()
        before_lifecycle = ws.query(KeyLifecycleEvent).count()
        before_audit = ws.query(AuditRecord).count()

    assert main(["copy", "--actor", "mark"], sides=sides) == 1

    with sides.service_session_factory() as service:
        assert not any(table_counts(service).values())
    with session_factory() as ws:
        assert ws.query(Document).count() == before_documents
        assert ws.query(KeyLifecycleEvent).count() == before_lifecycle
        assert ws.query(AuditRecord).count() == before_audit
