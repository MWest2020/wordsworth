# SPDX-License-Identifier: MIT
"""design.md "Tests": the refusals (maintenance off, target not empty, same
database, missing setting) and a failed check (exit 1, service tables
empty, wordsworth unchanged)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import func, select

from wordsworth import cutover_copy_cli, key_audit_pg
from wordsworth.keyservice.models import (DocumentKeyRecord, DocumentToken,
                                          KeyVaultRecord, KnownDocument, PiiMapping)
from wordsworth.models import AuditRecord

from cutover_copy_support import seeded_sides
from cutover_copy_support import close_sessions  # noqa: F401 -- autouse

_TARGET_TABLES = (KnownDocument, DocumentToken, KeyVaultRecord, PiiMapping, DocumentKeyRecord)


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _max_seq(session, model) -> int | None:
    return session.execute(select(func.max(model.seq))).scalar_one()


def test_copy_with_maintenance_off_exits_2_and_writes_nothing(
        session_factory, keyservice_session_factory, capsys):
    sides, *_ = seeded_sides(session_factory, keyservice_session_factory)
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


def _prime_and_refuse(session_factory, keyservice_session_factory, capsys, argv):
    """One row in the service's ``key_vault``, then ``argv``: exit 2, the
    table named, and nothing written on either side."""
    sides, *_ = seeded_sides(session_factory, keyservice_session_factory,
                             maintenance_on=True)
    with keyservice_session_factory() as prime:
        prime.add(KeyVaultRecord(key_id="preexisting", scope="_global",
                                 wrapped_material=b"x", status="active",
                                 created_at=datetime.now(timezone.utc)))
        prime.commit()
    with session_factory() as ww:
        before = _count(ww, key_audit_pg.KeyLifecycleEvent)

    assert cutover_copy_cli.main(argv, sides=sides) == 2
    assert "key_vault" in capsys.readouterr().err
    with keyservice_session_factory() as svc:
        assert [_count(svc, m) for m in _TARGET_TABLES] == [0, 0, 1, 0, 0]
    with session_factory() as ww:
        assert _count(ww, key_audit_pg.KeyLifecycleEvent) == before


def test_copy_with_nonempty_target_exits_2_names_the_table(
        session_factory, keyservice_session_factory, capsys):
    _prime_and_refuse(session_factory, keyservice_session_factory, capsys,
                      ["copy", "--actor", "mark"])


def test_rehearse_with_nonempty_target_exits_2(
        session_factory, keyservice_session_factory, capsys):
    _prime_and_refuse(session_factory, keyservice_session_factory, capsys,
                      ["rehearse", "--actor", "mark"])


def test_a_failed_check_exits_1_and_leaves_both_sides_unchanged(
        session_factory, keyservice_session_factory, capsys):
    sides, *_ = seeded_sides(session_factory, keyservice_session_factory,
                             corrupt=True, maintenance_on=True)

    with session_factory() as ww:
        lifecycle_count = _count(ww, key_audit_pg.KeyLifecycleEvent)
        lifecycle_head = _max_seq(ww, key_audit_pg.KeyLifecycleEvent)
        audit_count = _count(ww, AuditRecord)
        audit_head = _max_seq(ww, AuditRecord)

    code = cutover_copy_cli.main(["copy", "--actor", "mark"], sides=sides)
    assert code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["failed_checks"] == ["registry"] and report["committed"] is False
    assert report["tables"]["known_documents"] == 3

    with keyservice_session_factory() as svc:
        for model in _TARGET_TABLES:
            assert _count(svc, model) == 0
    with session_factory() as ww:
        assert _count(ww, key_audit_pg.KeyLifecycleEvent) == lifecycle_count
        assert _max_seq(ww, key_audit_pg.KeyLifecycleEvent) == lifecycle_head
        assert _count(ww, AuditRecord) == audit_count
        assert _max_seq(ww, AuditRecord) == audit_head


def _other_settings(monkeypatch):
    """Every setting but the databases', so a refusal names the one under test."""
    for name in ("WORDSWORTH_OPENBAO_URL", "WORDSWORTH_OPENBAO_TOKEN",
                 "WORDSWORTH_S3_ACCESS_KEY", "WORDSWORTH_S3_SECRET_KEY",
                 "KEYSERVICE_OPENBAO_URL", "KEYSERVICE_OPENBAO_TOKEN"):
        monkeypatch.setenv(name, "t")


def test_missing_keyservice_database_url_exits_2(monkeypatch, database_url, capsys):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    _other_settings(monkeypatch)
    monkeypatch.delenv("KEYSERVICE_DATABASE_URL", raising=False)
    code = cutover_copy_cli.main(["copy", "--actor", "mark"])
    assert code == 2
    assert "KEYSERVICE_DATABASE_URL" in capsys.readouterr().err


def test_missing_wordsworth_database_url_exits_2_not_a_default(monkeypatch, capsys):
    monkeypatch.delenv("WORDSWORTH_DATABASE_URL", raising=False)
    code = cutover_copy_cli.main(["rehearse", "--actor", "mark"])
    assert code == 2
    assert "WORDSWORTH_DATABASE_URL" in capsys.readouterr().err


def test_service_pointed_at_wordsworths_database_exits_2(monkeypatch, database_url, capsys):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    _other_settings(monkeypatch)
    monkeypatch.setenv("KEYSERVICE_DATABASE_URL", database_url)
    code = cutover_copy_cli.main(["copy", "--actor", "mark"])
    assert code == 2
    assert "same database" in capsys.readouterr().err
