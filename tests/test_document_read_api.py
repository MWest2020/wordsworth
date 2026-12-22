# SPDX-License-Identifier: MIT
"""``GET /documents/{id}/redacted.pdf`` admits a corpus reader as before, or
the recipient of a live, document-scoped grant on that one document
(share-recipient-read). Three callers, never requesting a refusal as
``lezer`` -- the side that does not hold the key.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.mapping_store import PostgresMappingStore
from wordsworth.pipeline import ingest, process
from wordsworth.pseudonymizer import Pseudonymizer

KEYS = {"klezer": "lezer", "kontvanger": "ontvanger", "kderde": "derde"}
_DETAIL = "caller not authorized for corpus read"


def _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder, pdf, kp):
    with session_factory() as s:
        doc = ingest(s, mem_store, pdf)
        s.commit()
        process(s, doc.id, mem_store,
                anonymizer=Pseudonymizer(kp, PostgresMappingStore(s)),
                search_index=mem_index, embedder=fake_embedder, key_provider=kp,
                mapping_store=PostgresMappingStore(s))
        s.commit()
        return doc.id


def _client(session_factory, mem_store, kp, **overrides):
    kwargs = dict(session_factory=session_factory, store=mem_store, key_provider=kp,
                  api_keys=KEYS, corpus_read_labels=["lezer"],
                  grant_store_factory=lambda s: PostgresGrantStore(s))
    kwargs.update(overrides)
    return TestClient(create_app(**kwargs))


def _issue(session_factory, document_id, **kw):
    with session_factory() as s:
        kw.setdefault("allowed_types", [])
        grant = PostgresGrantStore(s).issue("ontvanger", kw.pop("allowed_types"),
                                            "mark", document_id=document_id, **kw)
        s.commit()
        return grant.grant_id


def _get(client, doc_id, label):
    return client.get(f"/documents/{doc_id}/redacted.pdf",
                      headers={"X-API-Key": {"lezer": "klezer", "ontvanger": "kontvanger",
                                             "derde": "kderde"}[label]})


def test_before_the_grant_ontvanger_is_refused(session_factory, mem_store, mem_index,
                                                fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "ontvanger").status_code == 403


def test_after_the_grant_ontvanger_reads_the_pdf(session_factory, mem_store, mem_index,
                                                  fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    r = _get(c, doc_id, "ontvanger")
    assert r.status_code == 200
    assert r.content[:4] == b"%PDF"


def test_a_neighbour_in_the_same_dossier_stays_refused(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf,
        born_digital_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    neighbour_id = _ingest_and_process(session_factory, mem_store, mem_index,
                                       fake_embedder, born_digital_pdf, kp)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "ontvanger").status_code == 200
    assert _get(c, neighbour_id, "ontvanger").status_code == 403


def test_after_revoke_ontvanger_is_refused_again(session_factory, mem_store, mem_index,
                                                  fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    grant_id = _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "ontvanger").status_code == 200
    with session_factory() as s:
        PostgresGrantStore(s).revoke(grant_id, "mark")
        s.commit()
    assert _get(c, doc_id, "ontvanger").status_code == 403


def test_a_new_grant_after_that_revoke_opens_it_again(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    grant_id = _issue(session_factory, doc_id)
    with session_factory() as s:
        PostgresGrantStore(s).revoke(grant_id, "mark")
        s.commit()
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "ontvanger").status_code == 200


def test_an_expired_grant_is_refused(session_factory, mem_store, mem_index,
                                     fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    _issue(session_factory, doc_id,
          expires_at=datetime.now(timezone.utc) - timedelta(hours=1))
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "ontvanger").status_code == 403


def test_a_global_grant_alone_is_refused_even_with_allow_global_grants(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    with session_factory() as s:
        PostgresGrantStore(s).issue("ontvanger", [], "mark", document_id=None)
        s.commit()
    c = _client(session_factory, mem_store, kp, allow_global_grants=True)
    assert _get(c, doc_id, "ontvanger").status_code == 403


def test_an_unknown_id_is_refused_for_ontvanger(session_factory, mem_store):
    c = _client(session_factory, mem_store, InMemoryKeyProvider())
    assert _get(c, uuid4(), "ontvanger").status_code == 403


def test_derde_is_refused_on_the_shared_document(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "derde").status_code == 403


def test_a_refusal_does_not_tell_the_cases_apart(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    grant_id = _issue(
        session_factory, doc_id,
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1))
    with session_factory() as s:
        PostgresGrantStore(s).revoke(grant_id, "mark")
        s.commit()
    c = _client(session_factory, mem_store, kp)
    bodies = {
        "unknown": _get(c, uuid4(), "ontvanger"),
        "unshared": _get(c, doc_id, "derde"),
        "expired_and_revoked": _get(c, doc_id, "ontvanger"),
    }
    for name, resp in bodies.items():
        assert resp.status_code == 403, name
        assert resp.json() == {"detail": _DETAIL}, name


def test_reader_unaffected_404_for_unknown_id(session_factory, mem_store):
    c = _client(session_factory, mem_store, InMemoryKeyProvider())
    assert _get(c, uuid4(), "lezer").status_code == 404


def test_reader_unaffected_200_for_a_document_also_shared_with_someone_else(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    doc_id = _ingest_and_process(session_factory, mem_store, mem_index, fake_embedder,
                                 born_digital_pii_pdf, kp)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _get(c, doc_id, "lezer").status_code == 200


def test_the_gate_is_named_document_read():
    from wordsworth.read_gate import gate_of
    app = create_app(session_factory=lambda: None, store=object(),
                     api_keys=KEYS, corpus_read_labels=["lezer"])
    route = next(r for r in app.routes
                 if getattr(r, "path", None) == "/documents/{document_id}/redacted.pdf")
    assert gate_of(route) == "document-read"
