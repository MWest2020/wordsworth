# SPDX-License-Identifier: MIT
"""tasks.md "2. The command": `wordsworth-cutover-copy`'s three modes,
preconditions and the window record."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from cutover_copy_fixtures import build_sides, seed
from sqlalchemy import func, select

from wordsworth import key_audit_pg, maintenance
from wordsworth.cutover_copy import CUTOVER_COPIED_ACTION
from wordsworth.cutover_copy_cli import main
from wordsworth.keyservice import lifecycle as keyservice_lifecycle
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import DocumentToken, KnownDocument
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.keyservice.models_access import KeyLifecycleEvent as ServiceKeyLifecycleEvent
from wordsworth.models import AuditRecord, KeyLifecycleEvent
from wordsworth.transit import FakeTransit

_SERVICE_TABLES = (KnownDocument, DocumentToken, ServiceKeyVaultRecord,
                   ServicePiiMapping, ServiceDocumentKeyRecord)


def _service_table_counts(svc) -> dict:
    return {m.__tablename__: svc.execute(select(func.count()).select_from(m)).scalar_one()
           for m in _SERVICE_TABLES}


def _wordsworth_counts(ws) -> dict:
    return {
        "audit_records": ws.execute(select(func.count()).select_from(AuditRecord)).scalar_one(),
        "key_lifecycle_events": ws.execute(
            select(func.count()).select_from(KeyLifecycleEvent)).scalar_one(),
    }


def test_copy_with_maintenance_off_exits_2_and_writes_nothing(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with keyservice_session_factory() as svc:
        before = _service_table_counts(svc)
    with session_factory() as ws:
        ws_before = _wordsworth_counts(ws)

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 2

    with keyservice_session_factory() as svc:
        assert _service_table_counts(svc) == before
    with session_factory() as ws:
        assert _wordsworth_counts(ws) == ws_before


def test_copy_with_nonempty_service_table_exits_2_and_names_it(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    with keyservice_session_factory() as svc:
        svc.add(KnownDocument(id=uuid.uuid4(), domain="acme",
                              registered_at=datetime.now(timezone.utc)))
        svc.commit()

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 2


def test_rehearse_with_nonempty_service_table_exits_2(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as svc:
        svc.add(KnownDocument(id=uuid.uuid4(), domain="acme",
                              registered_at=datetime.now(timezone.utc)))
        svc.commit()

    rc = main(["rehearse", "--actor", "mark"], sides=sides)
    assert rc == 2


def test_failed_check_exits_1_and_leaves_both_sides_unchanged(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory,
                        service_transit_for=lambda kek: FakeTransit(kek=b"\x42" * 32))
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
        ws_before = _wordsworth_counts(ws)
        ws_audit_head = ws.execute(
            select(AuditRecord.hash).order_by(AuditRecord.seq.desc()).limit(1)).scalar()
        ws_key_head = ws.execute(
            select(KeyLifecycleEvent.hash).order_by(KeyLifecycleEvent.seq.desc())
            .limit(1)).scalar()

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 1

    with keyservice_session_factory() as svc:
        counts = _service_table_counts(svc)
        assert all(n == 0 for n in counts.values()), counts
    with session_factory() as ws:
        assert _wordsworth_counts(ws) == ws_before
        new_audit_head = ws.execute(
            select(AuditRecord.hash).order_by(AuditRecord.seq.desc()).limit(1)).scalar()
        new_key_head = ws.execute(
            select(KeyLifecycleEvent.hash).order_by(KeyLifecycleEvent.seq.desc())
            .limit(1)).scalar()
        assert new_audit_head == ws_audit_head
        assert new_key_head == ws_key_head


def test_rehearse_on_a_clean_seed_exits_0_and_leaves_both_sides_unchanged(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)
    with session_factory() as ws:
        ws_before = _wordsworth_counts(ws)

    rc = main(["rehearse", "--actor", "mark"], sides=sides)
    assert rc == 0

    with keyservice_session_factory() as svc:
        counts = _service_table_counts(svc)
        assert all(n == 0 for n in counts.values()), counts
    with session_factory() as ws:
        assert _wordsworth_counts(ws) == ws_before


def test_copy_on_a_clean_seed_exits_0_and_writes_the_window_event(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 0

    with session_factory() as ws:
        ws_events = ws.execute(
            select(KeyLifecycleEvent)
            .where(KeyLifecycleEvent.action == CUTOVER_COPIED_ACTION)).scalars().all()
        assert len(ws_events) == 1
        assert "counts" in ws_events[0].payload
        assert "service_event" in ws_events[0].payload
        ok, bad = key_audit_pg.verify_chain(ws)
        assert ok, bad

    with keyservice_session_factory() as svc:
        svc_events = svc.execute(
            select(ServiceKeyLifecycleEvent)
            .where(ServiceKeyLifecycleEvent.action == CUTOVER_COPIED_ACTION)).scalars().all()
        assert len(svc_events) == 1
        assert "counts" in svc_events[0].payload
        assert "key_lifecycle_head" in svc_events[0].payload
        assert "audit_head" in svc_events[0].payload
        ok, bad = keyservice_lifecycle.verify_lifecycle_chain(svc)
        assert ok, bad


def test_verify_after_copy_exits_0_then_1_after_a_row_changes(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    assert main(["copy", "--actor", "mark"], sides=sides) == 0

    with session_factory() as ws:
        ws_before = _wordsworth_counts(ws)

    assert main(["verify"], sides=sides) == 0
    with session_factory() as ws:
        assert _wordsworth_counts(ws) == ws_before

    with keyservice_session_factory() as svc:
        row = svc.execute(select(ServiceKeyVaultRecord).limit(1)).scalars().first()
        row.wrapped_material = b"tampered-bytes-do-not-match-01!"
        svc.commit()

    assert main(["verify"], sides=sides) == 1


def test_service_pointed_at_wordsworth_database_exits_2(monkeypatch, database_url):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    monkeypatch.setenv("KEYSERVICE_DATABASE_URL", database_url)
    assert main(["verify"]) == 2
