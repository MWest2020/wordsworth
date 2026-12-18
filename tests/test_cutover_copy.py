# SPDX-License-Identifier: MIT
"""`wordsworth-cutover-copy`'s three modes end to end (design.md "Tests"):
preconditions, a failed check, a clean `rehearse`, a clean `copy` and its
window event on each side, `verify`, and the service pointed at
wordsworth's own database."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from cutover_copy_fixtures import build_sides, fake_key_paths, seed_clean
from sqlalchemy import func, select

from wordsworth import cutover_copy, key_audit_pg, maintenance
from wordsworth.cutover_copy_cli import main
from wordsworth.keyservice import lifecycle as keyservice_lifecycle
from wordsworth.keyservice.models import DocumentToken, KnownDocument
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.keyservice.models_access import KeyLifecycleEvent as ServiceKeyLifecycleEvent
from wordsworth.models import AuditRecord, Document, DocumentPseudonym, KeyLifecycleEvent
from wordsworth.models import KeyVaultRecord, PiiMapping
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.transit import FakeTransit

_SERVICE_MODELS = (KnownDocument, DocumentToken, ServiceKeyVaultRecord,
                  ServicePiiMapping, ServiceDocumentKeyRecord)


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _service_table_counts(ssession) -> dict:
    return {model.__tablename__: _count(ssession, model) for model in _SERVICE_MODELS}


def _wordsworth_counts(wsession) -> dict:
    models = (Document, AuditRecord, KeyVaultRecord, PiiMapping, DocumentPseudonym,
             KeyLifecycleEvent)
    return {model.__tablename__: _count(wsession, model) for model in models}


def _wordsworth_heads(wsession) -> tuple:
    key_head = wsession.execute(
        select(KeyLifecycleEvent.hash).order_by(KeyLifecycleEvent.seq.desc()).limit(1)
    ).scalar_one_or_none()
    audit_head = wsession.execute(
        select(AuditRecord.hash).order_by(AuditRecord.seq.desc()).limit(1)
    ).scalar_one_or_none()
    return key_head, audit_head


def test_copy_with_maintenance_off_refuses(session_factory, keyservice_session_factory, capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed_clean(session_factory, objects, key_paths)
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert out["committed"] is False

    with keyservice_session_factory() as ssession:
        assert all(n == 0 for n in _service_table_counts(ssession).values())


def test_copy_refuses_when_service_tables_nonempty(session_factory, keyservice_session_factory,
                                                    capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    with session_factory() as wsession:
        maintenance.switch_on(wsession, actor="mark")
        wsession.commit()
    with keyservice_session_factory() as ssession:
        ssession.add(KnownDocument(id=uuid.uuid4(), domain="acme",
                                   registered_at=datetime.now(timezone.utc)))
        ssession.commit()
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert "known_documents" in out["error"]


def test_rehearse_refuses_when_service_tables_nonempty(session_factory, keyservice_session_factory,
                                                        capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    with keyservice_session_factory() as ssession:
        ssession.add(KnownDocument(id=uuid.uuid4(), domain="acme",
                                   registered_at=datetime.now(timezone.utc)))
        ssession.commit()
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)

    rc = main(["rehearse", "--actor", "mark"], sides=sides)
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert "known_documents" in out["error"]


def test_failed_check_leaves_both_sides_unchanged(session_factory, keyservice_session_factory):
    wrong_key_paths = fake_key_paths(service_transit=FakeTransit(kek=os.urandom(32)))
    objects = InMemoryObjectStore()
    seed_clean(session_factory, objects, wrong_key_paths)
    with session_factory() as wsession:
        maintenance.switch_on(wsession, actor="mark")
        wsession.commit()
        w_before = _wordsworth_counts(wsession)
        heads_before = _wordsworth_heads(wsession)
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=wrong_key_paths, objects=objects)

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 1

    with keyservice_session_factory() as ssession:
        assert all(n == 0 for n in _service_table_counts(ssession).values())
    with session_factory() as wsession:
        assert _wordsworth_counts(wsession) == w_before
        assert _wordsworth_heads(wsession) == heads_before


def test_rehearse_clean_seed_leaves_both_sides_unchanged(session_factory, keyservice_session_factory,
                                                          capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed_clean(session_factory, objects, key_paths)
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)
    with session_factory() as wsession:
        w_before = _wordsworth_counts(wsession)
    with keyservice_session_factory() as ssession:
        s_before = _service_table_counts(ssession)

    rc = main(["rehearse", "--actor", "mark"], sides=sides)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["committed"] is False

    with session_factory() as wsession:
        assert _wordsworth_counts(wsession) == w_before
    with keyservice_session_factory() as ssession:
        assert _service_table_counts(ssession) == s_before


def test_copy_clean_seed_commits_and_writes_the_window_event(session_factory,
                                                              keyservice_session_factory, capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed_clean(session_factory, objects, key_paths)
    with session_factory() as wsession:
        maintenance.switch_on(wsession, actor="mark")
        wsession.commit()
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)

    rc = main(["copy", "--actor", "mark"], sides=sides)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["committed"] is True
    assert out["window"]["wordsworth_seq"] and out["window"]["service_seq"]

    with session_factory() as wsession:
        ok, bad_seq = key_audit_pg.verify_chain(wsession)
        assert ok, bad_seq
        event = wsession.execute(
            select(KeyLifecycleEvent).where(KeyLifecycleEvent.action == cutover_copy.ACTION)
        ).scalar_one()
        assert event.payload["counts"]["known_documents"] == 3
        assert "service_event" in event.payload

    with keyservice_session_factory() as ssession:
        ok, bad_seq = keyservice_lifecycle.verify_lifecycle_chain(ssession)
        assert ok, bad_seq
        sevent = ssession.execute(
            select(ServiceKeyLifecycleEvent).where(ServiceKeyLifecycleEvent.action == cutover_copy.ACTION)
        ).scalar_one()
        assert sevent.payload["counts"]["known_documents"] == 3
        assert "wordsworth_key_lifecycle_head" in sevent.payload
        assert "wordsworth_audit_head" in sevent.payload


def test_verify_after_copy_then_after_a_change(session_factory, keyservice_session_factory, capsys):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed = seed_clean(session_factory, objects, key_paths)
    with session_factory() as wsession:
        maintenance.switch_on(wsession, actor="mark")
        wsession.commit()
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)
    assert main(["copy", "--actor", "mark"], sides=sides) == 0
    capsys.readouterr()

    rc = main(["verify"], sides=sides)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["committed"] is False

    with keyservice_session_factory() as ssession:
        row = ssession.get(KnownDocument, seed["live_id"])
        row.domain = "changed"
        ssession.commit()

    rc = main(["verify"], sides=sides)
    assert rc == 1


def test_service_pointed_at_wordsworth_database_refuses(database_url, monkeypatch, capsys):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    monkeypatch.setenv("KEYSERVICE_DATABASE_URL", database_url)

    rc = main(["verify"])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert "error" in out
