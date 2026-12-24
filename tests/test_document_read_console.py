# SPDX-License-Identifier: MIT
"""``/console/documents/{id}`` decides admission with the same ``document-read``
gate as ``GET /documents/{id}/redacted.pdf`` (share-recipient-read, tasks.md
section 2: "the same list of cases against /console/documents/{id}, as
ontvanger and derde"). The truth table of ``test_document_read_api.py``, run
against the console route. Every refusal is asserted as ``ontvanger`` or
``derde``, never as ``lezer``.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from wordsworth.grants import PostgresGrantStore
from wordsworth.keys import InMemoryKeyProvider

from test_document_read_api import _DETAIL, _client, _ingest_and_process, _issue

_KEY = {"lezer": "klezer", "ontvanger": "kontvanger", "derde": "kderde"}


def _page(client, doc_id, label):
    return client.get(f"/console/documents/{doc_id}",
                      headers={"X-API-Key": _KEY[label]})


def _doc(session_factory, mem_store, mem_index, fake_embedder, pdf):
    kp = InMemoryKeyProvider()
    return kp, _ingest_and_process(session_factory, mem_store, mem_index,
                                   fake_embedder, pdf, kp)


def test_before_and_after_the_grant(session_factory, mem_store, mem_index,
                                    fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    c = _client(session_factory, mem_store, kp)
    assert _page(c, doc_id, "ontvanger").status_code == 403
    _issue(session_factory, doc_id)
    r = _page(c, doc_id, "ontvanger")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]


def test_a_neighbour_stays_refused(session_factory, mem_store, mem_index,
                                   fake_embedder, born_digital_pii_pdf, born_digital_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    neighbour_id = _ingest_and_process(session_factory, mem_store, mem_index,
                                       fake_embedder, born_digital_pdf, kp)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _page(c, doc_id, "ontvanger").status_code == 200
    assert _page(c, neighbour_id, "ontvanger").status_code == 403


def test_revoke_then_a_new_grant(session_factory, mem_store, mem_index,
                                 fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    grant_id = _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _page(c, doc_id, "ontvanger").status_code == 200
    with session_factory() as s:
        PostgresGrantStore(s).revoke(grant_id, "mark")
        s.commit()
    assert _page(c, doc_id, "ontvanger").status_code == 403
    _issue(session_factory, doc_id)
    assert _page(c, doc_id, "ontvanger").status_code == 200


def test_an_expired_grant_is_refused(session_factory, mem_store, mem_index,
                                     fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    _issue(session_factory, doc_id,
           expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    c = _client(session_factory, mem_store, kp)
    assert _page(c, doc_id, "ontvanger").status_code == 403


def test_a_global_grant_alone_is_refused_even_with_allow_global_grants(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    with session_factory() as s:
        PostgresGrantStore(s).issue("ontvanger", [], "mark", document_id=None)
        s.commit()
    c = _client(session_factory, mem_store, kp, allow_global_grants=True)
    assert _page(c, doc_id, "ontvanger").status_code == 403


def test_derde_and_unknown_ids_get_the_same_refusal(
        session_factory, mem_store, mem_index, fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    answers = {"derde on the shared document": _page(c, doc_id, "derde"),
               "ontvanger on an unknown id": _page(c, uuid4(), "ontvanger")}
    for name, r in answers.items():
        assert r.status_code == 403, name
        assert r.json() == {"detail": _DETAIL}, name


def test_a_reader_is_unaffected(session_factory, mem_store, mem_index,
                                fake_embedder, born_digital_pii_pdf):
    kp, doc_id = _doc(session_factory, mem_store, mem_index, fake_embedder,
                      born_digital_pii_pdf)
    _issue(session_factory, doc_id)
    c = _client(session_factory, mem_store, kp)
    assert _page(c, doc_id, "lezer").status_code == 200
    # No 404 on this page for a reader: an unknown id renders "no text", as today.
    assert _page(c, uuid4(), "lezer").status_code == 200
