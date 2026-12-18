# SPDX-License-Identifier: MIT
"""`cutover_copy_verify.verify`: one test per check (design.md "The
checks"), each with one injected mismatch isolated to that check only --
every other check still passes."""
from __future__ import annotations

from cutover_copy_fixtures import fake_key_paths, seed_clean
from sqlalchemy import func, select

from wordsworth.cutover_copy_tables import copy_all
from wordsworth.cutover_copy_verify import verify
from wordsworth.keyservice.models import KnownDocument
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.keyservice.models import PiiMapping as ServicePiiMapping
from wordsworth.models import DocumentText
from wordsworth.object_store import InMemoryObjectStore


def _key_vault_count(ssession) -> int:
    return ssession.execute(
        select(func.count()).select_from(ServiceKeyVaultRecord)).scalar_one()


def _seeded_copy(session_factory, keyservice_session_factory):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed = seed_clean(session_factory, objects, key_paths)
    with session_factory() as wsession, keyservice_session_factory() as ssession:
        copy_all(wsession, ssession)
        ssession.commit()
    return key_paths, objects, seed


def _verify(session_factory, keyservice_session_factory, key_paths, objects):
    with session_factory() as wsession, keyservice_session_factory() as ssession:
        return verify(wsession, ssession, key_paths, objects)


def _flip_first_byte(data: bytes) -> bytes:
    out = bytearray(data)
    out[0] ^= 0xFF
    return bytes(out)


def test_counts_mismatch_is_a_missing_row(session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        ssession.delete(ssession.get(ServiceDocumentKeyRecord, seed["unsealed_object_key"]))
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["counts"]


def test_vault_mismatch_is_a_changed_wrapped_key(session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        row = ssession.get(ServiceKeyVaultRecord, seed["retired_key_id"])
        row.wrapped_material = _flip_first_byte(row.wrapped_material)
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["vault"]


def test_mappings_decrypt_mismatch_is_a_mapping_that_decrypts_differently(
        session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        row = ssession.get(ServicePiiMapping, seed["backfilled_token"])
        row.nonce = _flip_first_byte(row.nonce)
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["mappings_decrypt"]


def test_originals_open_mismatch_is_a_service_side_key_that_does_not_open(
        session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        row = ssession.get(ServiceDocumentKeyRecord, seed["sealed_object_key"])
        row.wrapped_material = _flip_first_byte(row.wrapped_material)
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["originals_open"]


def test_domains_mismatch_is_a_changed_domain(session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        row = ssession.get(KnownDocument, seed["live_id"])
        row.domain = "elsewhere"
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["domains"]


def test_registry_complete_mismatch_is_an_unregistered_token(
        session_factory, keyservice_session_factory):
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with session_factory() as wsession:
        row = wsession.get(DocumentText, seed["live_id"])
        row.anonymized_text = row.anonymized_text + " [PERSON:cccccccc]"
        wsession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["registry_complete"]


def test_verify_never_mints_even_on_a_missing_key_id(session_factory, keyservice_session_factory):
    """design.md "The checks", check 3: a mapping key is looked up by
    `key_id` only (`DurableKeyProvider.key`), never minted -- so the
    service's `key_vault` row count stays put, even when a `key_id` is
    missing on the service's side."""
    key_paths, objects, seed = _seeded_copy(session_factory, keyservice_session_factory)
    with keyservice_session_factory() as ssession:
        before = _key_vault_count(ssession)

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.ok

    with keyservice_session_factory() as ssession:
        assert _key_vault_count(ssession) == before
        row = ssession.get(ServicePiiMapping, seed["backfilled_token"])
        row.key_id = "nonexistent-key-id"
        ssession.commit()

    report = _verify(session_factory, keyservice_session_factory, key_paths, objects)
    assert report.failed_checks == ["mappings_decrypt"]

    with keyservice_session_factory() as ssession:
        assert _key_vault_count(ssession) == before
