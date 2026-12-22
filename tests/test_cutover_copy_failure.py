# SPDX-License-Identifier: MIT
"""design.md "Tests": the refusals (maintenance off, target not empty, same
database, missing setting) and a failed check (exit 1, service tables
empty, wordsworth unchanged)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from wordsworth import cutover_copy_cli, key_audit_pg, maintenance
from wordsworth.keyservice.models import (DocumentKeyRecord, DocumentToken,
                                          KeyVaultRecord, KnownDocument, PiiMapping)
from wordsworth.models import AuditRecord, DocumentText
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.transit import FakeTransit

from cutover_copy_support import make_sides, seed

_TARGET_TABLES = (KnownDocument, DocumentToken, KeyVaultRecord, PiiMapping, DocumentKeyRecord)


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _max_seq(session, model) -> int | None:
    return session.execute(select(func.max(model.seq))).scalar_one()


def _seeded_sides(session_factory, keyservice_session_factory, *, corrupt=False):
    objects = InMemoryObjectStore()
    transit = FakeTransit()
    with session_factory() as s:
        seeded = seed(s, objects, transit)
        if corrupt:
            # An orphan token in the live document's text, never registered
            # in document_pseudonyms -- check 6 (registry complete) fails,
            # with no other precondition disturbed.
            row = s.get(DocumentText, seeded.live_id)
            row.anonymized_text += " [ROGUE:deadbeef]"
        s.commit()
    sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                       wordsworth_transit=transit, service_transit=transit)
    return sides, seeded


def test_copy_with_maintenance_off_exits_2_and_writes_nothing(
        session_factory, keyservice_session_factory, capsys):
    sides, _ = _seeded_sides(session_factory, keyservice_session_factory)
    with session_factory() as ww:
        before = _count(ww, key_audit_pg.KeyLifecycleEvent)

    code = cutover_copy_cli.main(["copy", "--actor", "mark"], sides=sides)
    assert code == 2
    assert "maintenance" in capsys.readouterr().err

    with keyservice_session_factory() as svc:
        for model in _TARGET_TABLES:
            assert _count(svc, model) == 0
    with session_factory() as ww:
        assert _count(ww, key_audit_pg.KeyLifecycleEvent) == before


def test_copy_with_nonempty_target_exits_2_names_the_table(
        session_factory, keyservice_session_factory, capsys):
    sides, _ = _seeded_sides(session_factory, keyservice_session_factory)
    maintenance.switch_on(sides.wordsworth, actor="mark")
    sides.wordsworth.commit()
    with keyservice_session_factory() as prime:
        prime.add(KeyVaultRecord(key_id="preexisting", scope="_global",
                                 wrapped_material=b"x", status="active",
                                 created_at=datetime.now(timezone.utc)))
        prime.commit()

    code = cutover_copy_cli.main(["copy", "--actor", "mark"], sides=sides)
    assert code == 2
    assert "key_vault" in capsys.readouterr().err


def test_rehearse_with_nonempty_target_exits_2(session_factory, keyservice_session_factory):
    sides, _ = _seeded_sides(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as prime:
        prime.add(KeyVaultRecord(key_id="preexisting", scope="_global",
                                 wrapped_material=b"x", status="active",
                                 created_at=datetime.now(timezone.utc)))
        prime.commit()

    code = cutover_copy_cli.main(["rehearse", "--actor", "mark"], sides=sides)
    assert code == 2


def test_a_failed_check_exits_1_and_leaves_both_sides_unchanged(
        session_factory, keyservice_session_factory):
    sides, _ = _seeded_sides(session_factory, keyservice_session_factory, corrupt=True)
    maintenance.switch_on(sides.wordsworth, actor="mark")
    sides.wordsworth.commit()

    with session_factory() as ww:
        lifecycle_count = _count(ww, key_audit_pg.KeyLifecycleEvent)
        lifecycle_head = _max_seq(ww, key_audit_pg.KeyLifecycleEvent)
        audit_count = _count(ww, AuditRecord)
        audit_head = _max_seq(ww, AuditRecord)

    code = cutover_copy_cli.main(["copy", "--actor", "mark"], sides=sides)
    assert code == 1

    with keyservice_session_factory() as svc:
        for model in _TARGET_TABLES:
            assert _count(svc, model) == 0
    with session_factory() as ww:
        assert _count(ww, key_audit_pg.KeyLifecycleEvent) == lifecycle_count
        assert _max_seq(ww, key_audit_pg.KeyLifecycleEvent) == lifecycle_head
        assert _count(ww, AuditRecord) == audit_count
        assert _max_seq(ww, AuditRecord) == audit_head


def test_missing_keyservice_database_url_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("KEYSERVICE_DATABASE_URL", raising=False)
    code = cutover_copy_cli.main(["copy", "--actor", "mark"])
    assert code == 2
    assert "KEYSERVICE_DATABASE_URL" in capsys.readouterr().err


def test_service_pointed_at_wordsworths_database_exits_2(monkeypatch, database_url, capsys):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    monkeypatch.setenv("KEYSERVICE_DATABASE_URL", database_url)
    code = cutover_copy_cli.main(["copy", "--actor", "mark"])
    assert code == 2
    assert "same database" in capsys.readouterr().err
