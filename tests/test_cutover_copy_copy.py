# SPDX-License-Identifier: MIT
"""design.md "Tests": ``copy``, ``rehearse`` and ``verify`` on a clean seed,
the service rows, the window record on both sides and both chains, and an
export and verification of a range holding the ``cutover_copied`` event."""
from __future__ import annotations

from sqlalchemy import func, select

from wordsworth import cutover_copy, cutover_copy_cli, key_audit_export, key_audit_pg
from wordsworth.audit_export import InMemoryWormStore
from wordsworth.keyservice import lifecycle as keyservice_lifecycle
from wordsworth.keyservice.models import (DocumentKeyRecord, DocumentToken,
                                          KeyVaultRecord, KnownDocument, PiiMapping)
from wordsworth.models import AuditRecord

from cutover_copy_support import (MAPPING_PSEUDONYM, SEALED_OBJECT_KEY,
                                  UNSEALED_OBJECT_KEY, make_sides, seeded_sides)
from cutover_copy_support import close_sessions  # noqa: F401 -- autouse

_TARGET_TABLES = (KnownDocument, DocumentToken, KeyVaultRecord, PiiMapping, DocumentKeyRecord)


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _seeded(session_factory, keyservice_session_factory):
    """A clean seed with maintenance on, as a real ``copy`` requires."""
    return seeded_sides(session_factory, keyservice_session_factory, maintenance_on=True)


def _state(session_factory, keyservice_session_factory) -> dict:
    """Row counts on both sides, chains included."""
    with session_factory() as ww, keyservice_session_factory() as svc:
        state = {m.__name__: _count(svc, m) for m in _TARGET_TABLES}
        state["svc_lifecycle"] = _count(svc, keyservice_lifecycle.KeyLifecycleEvent)
        state["ww_lifecycle"] = _count(ww, key_audit_pg.KeyLifecycleEvent)
        state["ww_audit"] = _count(ww, AuditRecord)
    return state


def test_rehearse_clean_seed_exits_ok_and_rolls_back(session_factory, keyservice_session_factory):
    sides, _, _, _ = _seeded(session_factory, keyservice_session_factory)
    before = _state(session_factory, keyservice_session_factory)
    result = cutover_copy.run(sides, mode="rehearse", actor="mark")
    assert result["committed"] is False
    assert result["failed_checks"] == []
    assert result["tables"]["known_documents"] == 3
    after = _state(session_factory, keyservice_session_factory)
    assert after == before
    assert all(after[m.__name__] == 0 for m in _TARGET_TABLES)


def test_copy_clean_seed_commits_and_copies_every_table(session_factory, keyservice_session_factory):
    sides, seeded, _, _ = _seeded(session_factory, keyservice_session_factory)
    result = cutover_copy.run(sides, mode="copy", actor="mark")
    assert result["committed"] is True
    assert result["failed_checks"] == []
    assert result["unsealed_key_rows"] == 1

    with keyservice_session_factory() as check:
        live = check.get(KnownDocument, seeded.live_id)
        assert live.domain == "dienst-a" and live.deleted_at is None
        deleted = check.get(KnownDocument, seeded.deleted_id)
        assert deleted.deleted_at is not None
        legacy = check.get(KnownDocument, seeded.legacy_id)
        assert legacy.domain == "_global"

        active = check.get(KeyVaultRecord, seeded.active_key_id)
        retired = check.get(KeyVaultRecord, seeded.retired_key_id)
        assert active.status == "active" and retired.status == "retired"

        mapping = check.get(PiiMapping, MAPPING_PSEUDONYM)
        assert mapping is not None

        sealed_row = check.get(DocumentKeyRecord, SEALED_OBJECT_KEY)
        unsealed_row = check.get(DocumentKeyRecord, UNSEALED_OBJECT_KEY)
        assert sealed_row.sealed_at is not None
        assert unsealed_row.sealed_at is None

        sources = dict(check.execute(
            select(DocumentToken.source, func.count())
            .group_by(DocumentToken.source)).tuples().all())
        assert sources == {"copied_minted": 1, "copied_backfilled": 1}


def test_copy_writes_the_window_event_on_both_sides(session_factory, keyservice_session_factory):
    sides, _, _, _ = _seeded(session_factory, keyservice_session_factory)
    cutover_copy.run(sides, mode="copy", actor="mark")

    with session_factory() as ww:
        ok, bad = key_audit_pg.verify_chain(ww)
        assert (ok, bad) == (True, None)
        events = [e for e in ww.execute(select(key_audit_pg.KeyLifecycleEvent)).scalars()
                 if e.action == cutover_copy.CUTOVER_COPIED_ACTION]
        assert len(events) == 1
        ww_payload = events[0].payload
        assert "service_event_seq" in ww_payload and "service_event_hash" in ww_payload
        assert not ({"seq", "ts", "stage", "action", "actor", "prev_hash", "hash"} & ww_payload.keys())

    with keyservice_session_factory() as svc:
        ok, bad = keyservice_lifecycle.verify_lifecycle_chain(svc)
        assert (ok, bad) == (True, None)
        svc_events = [e for e in svc.execute(
            select(keyservice_lifecycle.KeyLifecycleEvent)).scalars()
            if e.action == cutover_copy.CUTOVER_COPIED_ACTION]
        assert len(svc_events) == 1
        svc_payload = svc_events[0].payload
        for field in ("lifecycle_head_seq", "lifecycle_head_hash",
                      "audit_head_seq", "audit_head_hash"):
            assert field in svc_payload
        assert not ({"seq", "ts", "action", "actor", "prev_hash", "hash"} & svc_payload.keys())
        assert svc_events[0].seq == ww_payload["service_event_seq"]
        assert svc_events[0].hash == ww_payload["service_event_hash"]


def test_verify_after_copy_exits_ok_and_writes_nothing(session_factory, keyservice_session_factory):
    sides, _, objects, transit = _seeded(session_factory, keyservice_session_factory)
    cutover_copy.run(sides, mode="copy", actor="mark")

    with keyservice_session_factory() as svc:
        before = {model: _count(svc, model) for model in _TARGET_TABLES}

    verify_sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                              wordsworth_transit=transit, service_transit=transit)
    result = cutover_copy.run(verify_sides, mode="verify")
    assert result["committed"] is False
    assert result["failed_checks"] == []

    with keyservice_session_factory() as svc:
        after = {model: _count(svc, model) for model in _TARGET_TABLES}
    assert before == after


def test_cutover_copied_range_exports_and_verifies(session_factory, keyservice_session_factory):
    sides, _, _, _ = _seeded(session_factory, keyservice_session_factory)
    cutover_copy.run(sides, mode="copy", actor="mark")

    with session_factory() as ww:
        store = InMemoryWormStore()
        res = key_audit_export.export_key_lifecycle_worm(ww, store, retention_days=3650)
        stored = store.get(res.object_key).decode()
        assert key_audit_pg.verify_jsonl(stored) == (True, None)
        assert cutover_copy.CUTOVER_COPIED_ACTION in stored


def test_verify_after_a_changed_row_exits_1(session_factory, keyservice_session_factory):
    sides, seeded, objects, transit = _seeded(session_factory, keyservice_session_factory)
    cutover_copy.run(sides, mode="copy", actor="mark")
    with keyservice_session_factory() as svc:
        svc.get(KnownDocument, seeded.live_id).domain = "somewhere-else"
        svc.commit()

    verify_sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                              wordsworth_transit=transit, service_transit=transit)
    assert cutover_copy_cli.main(["verify"], sides=verify_sides) == 1
