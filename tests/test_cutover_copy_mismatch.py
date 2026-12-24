# SPDX-License-Identifier: MIT
"""design.md "Tests": one injected mismatch per check, each failing exactly
that check. A mismatch is injected by calling
``cutover_copy_tables.copy_all`` and then changing one row in the service
session before ``cutover_copy_verify.verify``."""
from __future__ import annotations

from sqlalchemy import func, select

from wordsworth import cutover_copy_keys, cutover_copy_tables, cutover_copy_verify
from wordsworth.keyservice.models import (DocumentKeyRecord, DocumentToken,
                                          KeyVaultRecord, KnownDocument, PiiMapping)
from wordsworth.models import DocumentText
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.transit import FakeTransit

from cutover_copy_support import BACKFILLED_TOKEN, MAPPING_PSEUDONYM, SEALED_OBJECT_KEY, seed
from cutover_copy_support import close_sessions  # noqa: F401 -- autouse


def _copied(session_factory, keyservice_session_factory, *, before_copy=None):
    objects = InMemoryObjectStore()
    transit = FakeTransit()
    with session_factory() as s:
        seeded = seed(s, objects, transit)
        if before_copy:
            before_copy(s, seeded)
        s.commit()

    ww = session_factory()
    svc = keyservice_session_factory()
    keys = cutover_copy_keys.from_fake(ww, svc, wordsworth_transit=transit,
                                       service_transit=transit)
    cutover_copy_tables.copy_all(ww, svc)
    return ww, svc, objects, keys, seeded


def _verify(ww, svc, objects, keys):
    return cutover_copy_verify.verify_all(
        ww, svc, objects=objects, wordsworth_keys=keys.wordsworth_mappings,
        service_keys=keys.service_mappings, wordsworth_originals=keys.wordsworth_originals,
        service_originals=keys.service_originals)


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def test_counts_mismatch_is_a_missing_row(session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    row = svc.execute(select(DocumentToken).where(
        DocumentToken.document_id == seeded.live_id,
        DocumentToken.token == BACKFILLED_TOKEN)).scalars().one()
    svc.delete(row)
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["counts"]
    assert report.checks["counts"].failed >= 1


def test_vault_mismatch_is_a_changed_wrapped_key(session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    row = svc.get(KeyVaultRecord, seeded.retired_key_id)
    row.wrapped_material = bytes(b ^ 0xFF for b in row.wrapped_material)
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["vault"]
    assert report.checks["vault"].failed == 1


def test_mappings_mismatch_decrypts_differently(session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    row = svc.get(PiiMapping, MAPPING_PSEUDONYM)
    row.nonce = bytes(b ^ 0xFF for b in row.nonce)
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["mappings"]
    assert report.checks["mappings"].failed == 1


def test_mappings_mismatch_missing_key_id_does_not_mint(
        session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    before = _count(svc, KeyVaultRecord)
    row = svc.get(KeyVaultRecord, seeded.active_key_id)
    svc.delete(row)
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert "mappings" in report.failed_checks
    assert _count(svc, KeyVaultRecord) == before - 1  # unchanged by verification; never mints


def test_originals_mismatch_is_a_key_that_does_not_open_it(
        session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    row = svc.get(DocumentKeyRecord, SEALED_OBJECT_KEY)
    row.wrapped_material = bytes(b ^ 0xFF for b in row.wrapped_material)
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["originals"]
    assert report.checks["originals"].failed == 1


def test_domains_mismatch_is_a_changed_domain(session_factory, keyservice_session_factory):
    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory)
    row = svc.get(KnownDocument, seeded.live_id)
    row.domain = "somewhere-else"
    svc.flush()

    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["domains"]
    assert report.checks["domains"].failed == 1


def test_registry_mismatch_is_an_unregistered_token_in_the_text(
        session_factory, keyservice_session_factory):
    def inject(session, seeded):
        row = session.get(DocumentText, seeded.live_id)
        row.anonymized_text += " [ROGUE:deadbeef]"

    ww, svc, objects, keys, seeded = _copied(session_factory, keyservice_session_factory,
                                             before_copy=inject)
    report = _verify(ww, svc, objects, keys)
    assert report.failed_checks == ["registry"]
    assert report.checks["registry"].failed == 1
