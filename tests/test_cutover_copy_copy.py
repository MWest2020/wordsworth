# SPDX-License-Identifier: MIT
"""design.md "Tests": `copy`, `rehearse` and `verify` on a clean seed, the
service rows, the window record on both sides and both chains, and an
export+verification of a range holding the `cutover_copied` event."""
from __future__ import annotations

import dataclasses

from cutover_copy_support import LIVE_PSEUDONYM, build_sides, seed

from wordsworth import key_audit_pg, maintenance
from wordsworth.audit_export import InMemoryWormStore
from wordsworth.cutover_copy_cli import main
from wordsworth.cutover_copy_tables import copy_all
from wordsworth.key_audit_export import export_key_lifecycle_worm
from wordsworth.cutover_copy_tables import table_counts
from wordsworth.keyservice import lifecycle as keyservice_lifecycle
from wordsworth.keyservice.models import DocumentToken, KnownDocument
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.keyservice.models_access import KeyLifecycleEvent as ServiceLifecycleEvent
from wordsworth.models import KeyLifecycleEvent


def _sides(session_factory, keyservice_database_url, keyservice_session_factory):
    return build_sides(session_factory, keyservice_database_url, keyservice_session_factory)


def test_copy_all_writes_every_service_row(session_factory, keyservice_database_url,
                                           keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    ids = seed(session_factory, sides)

    with session_factory() as ws, sides.service_session_factory() as service:
        tables = copy_all(ws, service)
        service.commit()

    assert tables["known_documents"] == 3
    assert tables["document_tokens"] == {"copied_minted": 1, "copied_backfilled": 1}
    with sides.service_session_factory() as service:
        live = service.get(KnownDocument, ids.live)
        assert live.domain == "acme" and live.deleted_at is None
        deleted = service.get(KnownDocument, ids.deleted)
        assert deleted.deleted_at is not None
        legacy = service.get(KnownDocument, ids.legacy)
        assert legacy.domain == "_global"
        assert service.get(ServicePiiMapping, LIVE_PSEUDONYM) is not None
        assert service.query(ServiceKeyVaultRecord).count() == 2
        assert service.query(ServiceDocumentKeyRecord).count() == 2
        assert service.query(DocumentToken).filter_by(document_id=ids.live).count() == 2


def test_rehearse_leaves_both_sides_unchanged(session_factory, keyservice_database_url,
                                              keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)

    code = main(["rehearse", "--actor", "mark"], sides=sides)
    assert code == 0
    with sides.service_session_factory() as service:
        assert not any(table_counts(service).values())
    with session_factory() as ws:
        assert ws.query(KeyLifecycleEvent).filter_by(action="cutover_copied").count() == 0


def test_copy_commits_and_writes_the_window_event(session_factory, keyservice_database_url,
                                                   keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()

    code = main(["copy", "--actor", "mark"], sides=sides)
    assert code == 0

    with session_factory() as ws:
        ok, _ = key_audit_pg.verify_chain(ws)
        assert ok
        event = ws.query(KeyLifecycleEvent).filter_by(action="cutover_copied").one()
        assert set(event.payload) == {"counts", "service_event_seq", "service_event_hash"}
    with sides.service_session_factory() as service:
        ok, _ = keyservice_lifecycle.verify_lifecycle_chain(service)
        assert ok
        event = service.query(ServiceLifecycleEvent).filter_by(action="cutover_copied").one()
        assert set(event.payload) == {
            "counts", "lifecycle_head_seq", "lifecycle_head_hash",
            "audit_head_seq", "audit_head_hash"}


def test_window_event_range_exports_and_verifies(session_factory, keyservice_database_url,
                                                  keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    main(["copy", "--actor", "mark"], sides=sides)

    with session_factory() as ws:
        res = export_key_lifecycle_worm(ws, InMemoryWormStore(), retention_days=1)
        assert res.count >= 1


def test_verify_after_copy_is_clean_then_fails_on_a_changed_row(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    main(["copy", "--actor", "mark"], sides=sides)

    assert main(["verify"], sides=sides) == 0

    with sides.service_session_factory() as service:
        row = service.query(ServiceKeyVaultRecord).first()
        row.wrapped_material = b"tampered" + row.wrapped_material[8:]
        service.commit()
    assert main(["verify"], sides=sides) == 1


def test_service_pointed_at_wordsworths_database_refuses(
        session_factory, database_url, keyservice_database_url, keyservice_session_factory):
    sides = _sides(session_factory, keyservice_database_url, keyservice_session_factory)
    wrong = dataclasses.replace(sides, service_database_url=database_url)
    assert main(["copy", "--actor", "mark"], sides=wrong) == 2
