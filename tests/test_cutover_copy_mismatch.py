# SPDX-License-Identifier: MIT
"""tasks.md "1. The copy", `cutover_copy_verify.py` bullet: one injected
mismatch per check, each failing exactly that check and no other."""
from __future__ import annotations

from datetime import datetime, timezone

from cutover_copy_fixtures import RETIRED_KEY_ID, build_sides, seed
from wordsworth.cutover_copy_tables import copy_all
from wordsworth.cutover_copy_verify import verify
from wordsworth.keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.models import DocumentText
from wordsworth.transit import FakeTransit


def test_counts_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                               keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        svc.add(ServiceKeyVaultRecord(
            key_id="extra-unmatched-key", scope="unused", wrapped_material=b"junk",
            status="active", created_at=datetime.now(timezone.utc)))
        svc.flush()
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["counts"]


def test_vault_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                              keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        row = svc.get(ServiceKeyVaultRecord, RETIRED_KEY_ID)
        row.wrapped_material = b"tampered-bytes-do-not-match-01!"
        svc.flush()
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["vault"]


def test_mappings_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                                 keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        # Reassigned after `Sides` was built: `service_doc_keys` already
        # holds its own (correct) transit closure, so this touches only the
        # mapping-key path (check 3), never the originals path (check 4).
        sides.service_transit_for = lambda kek: FakeTransit(kek=b"\x99" * 32)
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["mappings_decrypt"]


def test_originals_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                                   keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seed(session_factory, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        sides.service_doc_keys = ServiceDocumentKeys(lambda kek: FakeTransit(kek=b"\x77" * 32))
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["originals_open"]


def test_domains_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                                keyservice_session_factory):
    from wordsworth.keyservice.models import KnownDocument

    sides = build_sides(session_factory, keyservice_session_factory)
    seeded = seed(session_factory, transit_for=sides.wordsworth_transit_for,
                 objects=sides.wordsworth_objects)

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        row = svc.get(KnownDocument, seeded.live_id)
        row.domain = "not-the-real-domain"
        svc.flush()
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["domains"]


def test_registry_mismatch_fails_only_that_check(session_factory, keyservice_database_url,
                                                 keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_session_factory)
    seeded = seed(session_factory, transit_for=sides.wordsworth_transit_for,
                 objects=sides.wordsworth_objects)
    with session_factory() as session:
        session.add(DocumentText(document_id=seeded.live_id,
                                 anonymized_text="tekst met [PERSON:99999999] erin"))
        session.commit()

    with session_factory() as ws, keyservice_session_factory() as svc:
        copy_all(ws, svc)
        report = verify(ws, svc, sides)

    assert report.failed_checks == ["registry_complete"]
