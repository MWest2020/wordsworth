# SPDX-License-Identifier: MIT
"""design.md "The checks": one injected mismatch per check, each failing
exactly that check."""
from __future__ import annotations

from cutover_copy_support import (LIVE_PSEUDONYM, SEALED_KEY, UNSEALED_KEY,
                                  build_sides, seed)

from wordsworth.crypto import encrypt
from wordsworth.cutover_copy_tables import copy_all
from wordsworth.cutover_copy_verify import verify
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import KnownDocument
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.models import DocumentText


def _copied(session_factory, keyservice_database_url, keyservice_session_factory):
    sides = build_sides(session_factory, keyservice_database_url, keyservice_session_factory)
    ids = seed(session_factory, sides)
    with session_factory() as ws, sides.service_session_factory() as service:
        copy_all(ws, service)
        service.commit()
    return sides, ids


def _verify(session_factory, sides):
    with session_factory() as ws, sides.service_session_factory() as service:
        return verify(ws, service, sides.key_paths, sides.objects)


def test_missing_row_fails_counts(session_factory, keyservice_database_url,
                                  keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with sides.service_session_factory() as service:
        service.delete(service.get(ServiceDocumentKeyRecord, UNSEALED_KEY))
        service.commit()
    assert verify_check(session_factory, sides) == ["counts"]


def test_changed_wrapped_key_fails_vault(session_factory, keyservice_database_url,
                                        keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with sides.service_session_factory() as service:
        # The retired key: no pii_mappings row references it, so tampering it
        # cannot also fail the mappings check.
        row = service.query(ServiceKeyVaultRecord).filter_by(status="retired").one()
        row.wrapped_material = b"x" + row.wrapped_material[1:]
        service.commit()
    assert verify_check(session_factory, sides) == ["vault"]


def test_differently_decrypting_mapping_fails_mappings(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with sides.service_session_factory() as service:
        row = service.get(ServicePiiMapping, LIVE_PSEUDONYM)
        with session_factory() as ws:
            key = sides.key_paths.wordsworth_keys(ws).key(row.key_id)
        row.ciphertext, row.nonce = encrypt(key.material, "A different name entirely")
        service.commit()
    assert verify_check(session_factory, sides) == ["mappings"]


def test_key_that_does_not_open_fails_originals(session_factory, keyservice_database_url,
                                                 keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with sides.service_session_factory() as service:
        row = service.get(ServiceDocumentKeyRecord, SEALED_KEY)
        row.wrapped_material = b"x" + row.wrapped_material[1:]
        service.commit()
    assert verify_check(session_factory, sides) == ["originals"]


def test_changed_domain_fails_domains(session_factory, keyservice_database_url,
                                      keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with sides.service_session_factory() as service:
        service.get(KnownDocument, ids.live).domain = "someone-else"
        service.commit()
    assert verify_check(session_factory, sides) == ["domains"]


def test_token_missing_from_registry_fails_registry(
        session_factory, keyservice_database_url, keyservice_session_factory):
    sides, ids = _copied(session_factory, keyservice_database_url, keyservice_session_factory)
    with session_factory() as ws:
        # A token now in the live document's text that was never registered
        # (and so never copied) anywhere -- row counts stay exactly as copied.
        row = ws.get(DocumentText, ids.live)
        row.anonymized_text = row.anonymized_text + " [ORG:ffffffff]"
        ws.commit()
    assert verify_check(session_factory, sides) == ["registry"]


def verify_check(session_factory, sides):
    report = _verify(session_factory, sides)
    return report.failed_checks
