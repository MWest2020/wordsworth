# SPDX-License-Identifier: MIT
"""design.md "Transaction contract": the in-process driver stays inside the
caller's transaction and commits nothing itself; the service commits on its
own side before it answers, regardless of what the caller does afterwards.
One test per side, per operation."""
from __future__ import annotations

from key_operations_fixtures import (inprocess_factory, new_document,
                                     pseudonymise_and_link_inprocess, service_factory)
from wordsworth.document_keys import DocumentKeyRecord
from wordsworth.key_operations import Item
from wordsworth.keyservice.models import DocumentKeyRecord as ServiceKeyRow
from wordsworth.keyservice.models import DocumentToken
from wordsworth.models import DocumentPseudonym, PiiMapping


def test_inprocess_pseudonymise_rolls_back_with_the_caller(session_factory):
    factory, _originals = inprocess_factory(session_factory)
    document_id = new_document(session_factory)
    with session_factory() as session:
        tokens = factory(session).pseudonymise(
            document_id, "acme", [Item("PERSON", "Jan Jansen")])
        session.rollback()

    with session_factory() as session:
        assert all(session.get(PiiMapping, token) is None for token in tokens)


def test_inprocess_delete_document_rolls_back_with_the_caller(session_factory):
    factory, originals = inprocess_factory(session_factory)
    document_id = new_document(session_factory)
    with session_factory() as session:
        originals.put_original(session, document_id, "documents/a", b"plaintext")
        session.commit()
    pseudonymise_and_link_inprocess(
        session_factory, factory, document_id, "acme", [Item("PERSON", "Jan Jansen")])

    with session_factory() as session:
        factory(session).delete_document(document_id)
        session.rollback()

    with session_factory() as session:
        assert session.get(DocumentKeyRecord, "documents/a") is not None
        assert session.query(DocumentPseudonym).filter_by(
            document_id=document_id).count() == 1


def test_service_pseudonymise_commits_regardless_of_the_callers_rollback(
        session_factory, keyservice_database_url, keyservice_session_factory):
    factory, _client, _objects = service_factory(
        keyservice_database_url, keyservice_session_factory)
    document_id = new_document(session_factory)
    with session_factory() as session:
        tokens = factory(session).pseudonymise(
            document_id, "acme", [Item("PERSON", "Jan Jansen")])
        session.rollback()

    with keyservice_session_factory() as ks_session:
        rows = ks_session.query(DocumentToken).filter_by(document_id=document_id).all()
    assert sorted(r.token for r in rows) == sorted(tokens)


def test_service_delete_document_commits_regardless_of_the_callers_rollback(
        session_factory, keyservice_database_url, keyservice_session_factory):
    factory, client, objects = service_factory(
        keyservice_database_url, keyservice_session_factory)
    document_id = new_document(session_factory)
    resp = client.post(
        f"/v1/originals/{document_id}/seal",
        params={"domain": "acme", "object_key": "documents/a"}, content=b"plaintext")
    assert resp.status_code == 200
    objects.put("documents/a", resp.content)

    with session_factory() as session:
        factory(session).delete_document(document_id)
        session.rollback()

    with keyservice_session_factory() as ks_session:
        assert ks_session.get(ServiceKeyRow, "documents/a") is None
