# SPDX-License-Identifier: MIT
"""Console pages for a caller admitted by a share alone (share-recipient-read):
``/console/gedeeld`` and the narrow document page. Three callers, as
tasks.md prescribes: ``lezer`` (on the corpus-read list), ``ontvanger`` (the
recipient) and ``derde`` (logged in, on no list, no grant) -- a refusal is
never requested as ``lezer``, the side that holds the key.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from wordsworth import audit
from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.models import Document, DocumentText
from wordsworth.pipeline import register

KEYS = {"s3cret-lezer": "lezer", "s3cret-ontvanger": "ontvanger",
        "s3cret-derde": "derde"}


def _app(session_factory):
    return TestClient(
        create_app(session_factory=session_factory, api_keys=KEYS,
                   corpus_read_labels=["lezer"],
                   grant_store_factory=lambda s: PostgresGrantStore(s)),
        follow_redirects=False, base_url="https://testserver")


def _login(c, label):
    key = next(k for k, v in KEYS.items() if v == label)
    c.post("/console/login", data={"key": key})


def _doc(session_factory, filename, text="[BSN:aabbccdd]"):
    with session_factory() as s:
        d = register(s, filename, filename=filename)
        s.merge(DocumentText(document_id=d.id, anonymized_text=text))
        s.commit()
        return d.id


def _issue(session_factory, document_id, recipient="ontvanger", **kw):
    with session_factory() as s:
        allowed = kw.pop("allowed_types", [])
        g = PostgresGrantStore(s).issue(recipient, allowed, "mark",
                                        document_id=document_id, **kw)
        s.commit()
        return g.grant_id


def test_gedeeld_lists_one_row_per_document_ignoring_a_revoked_grant(
        session_factory):
    doc_id = _doc(session_factory, "a.pdf")
    g1 = _issue(session_factory, doc_id)
    with session_factory() as s:
        PostgresGrantStore(s).revoke(g1, "mark")
        s.commit()
    _issue(session_factory, doc_id)   # a newer, active one on the same document

    c = _app(session_factory)
    _login(c, "ontvanger")
    page = c.get("/console/gedeeld").text
    assert page.count(f"/console/documents/{doc_id}") == 1


def test_gedeeld_lists_exactly_the_one_live_shared_document(session_factory):
    """console spec, "The list shows only live, shared documents": a live
    grant on A, a revoked one on B, an expired one on C, an active grant on a
    deleted document, one on a superseded copy, and a global grant -- only A
    is listed."""
    with session_factory() as s:
        a = Document(object_key="documents/" + "a" * 32)
        b = Document(object_key="documents/" + "b" * 32)
        c = Document(object_key="documents/" + "c" * 32)
        deleted = Document(object_key="documents/" + "d" * 32)
        survivor = Document(object_key="documents/" + "e" * 32)
        copy = Document(object_key="documents/" + "f" * 32)
        s.add_all([a, b, c, deleted, survivor, copy])
        s.flush()
        for doc, state in ((a, "extracted"), (b, "extracted"), (c, "extracted"),
                           (deleted, "deleted"), (survivor, "extracted"),
                           (copy, "extracted")):
            audit.append(s, document_id=doc.id, from_state=None, to_state=state,
                         step="test")
        copy.superseded_by = survivor.id
        store = PostgresGrantStore(s)
        store.issue("ontvanger", [], "mark", document_id=a.id)
        revoked = store.issue("ontvanger", [], "mark", document_id=b.id)
        store.revoke(revoked.grant_id, "mark")
        store.issue("ontvanger", [], "mark", document_id=c.id,
                    expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        store.issue("ontvanger", [], "mark", document_id=deleted.id)
        store.issue("ontvanger", [], "mark", document_id=copy.id)
        store.issue("ontvanger", [], "mark", document_id=None)
        s.commit()
        a_id = a.id

    c = _app(session_factory)
    _login(c, "ontvanger")
    page = c.get("/console/gedeeld").text
    assert page.count("/console/documents/") == 1
    assert f"/console/documents/{a_id}" in page


def test_gedeeld_is_empty_for_derde_and_names_the_caller(session_factory):
    _doc(session_factory, "a.pdf")   # exists, but shared with nobody
    c = _app(session_factory)
    _login(c, "derde")
    page = c.get("/console/gedeeld").text
    assert "derde" in page
    assert "/console/documents/" not in page


def test_a_reader_keeps_the_full_nav_on_gedeeld(session_factory):
    c = _app(session_factory)
    _login(c, "lezer")
    page = c.get("/console/gedeeld").text
    assert "alle documenten" in page and "zoeken" in page


def test_recipients_document_page_hides_other_recipients_grant(session_factory):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id, recipient="ontvanger")
    _issue(session_factory, doc_id, recipient="iemand-anders")

    c = _app(session_factory)
    _login(c, "ontvanger")
    page = c.get(f"/console/documents/{doc_id}").text
    assert "ontvanger" in page
    assert "iemand-anders" not in page


def test_lezers_document_page_still_shows_every_grant(session_factory):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id, recipient="ontvanger")
    _issue(session_factory, doc_id, recipient="iemand-anders")

    c = _app(session_factory)
    _login(c, "lezer")
    page = c.get(f"/console/documents/{doc_id}").text
    assert "ontvanger" in page and "iemand-anders" in page


def test_recipients_own_grant_shows_even_past_the_fifty_row_cap(session_factory):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id, recipient="ontvanger")
    for i in range(60):
        _issue(session_factory, doc_id, recipient=f"iemand-{i}")

    c = _app(session_factory)
    _login(c, "ontvanger")
    page = c.get(f"/console/documents/{doc_id}").text
    assert "ontvanger" in page
    assert "Onthul" in page   # the reveal button for his own grant


def test_no_filename_for_a_recipient_title_and_gedeeld(session_factory):
    doc_id = _doc(session_factory, "jan-jansen-besluit.pdf")
    _issue(session_factory, doc_id)

    c = _app(session_factory)
    _login(c, "ontvanger")
    doc_page = c.get(f"/console/documents/{doc_id}").text
    gedeeld_page = c.get("/console/gedeeld").text
    assert "jan-jansen-besluit" not in doc_page
    assert "jan-jansen-besluit" not in gedeeld_page
    assert "document " in doc_page and "document " in gedeeld_page


def test_a_reader_still_sees_the_filename(session_factory):
    doc_id = _doc(session_factory, "jan-jansen-besluit.pdf")
    c = _app(session_factory)
    _login(c, "lezer")
    assert "jan-jansen-besluit" in c.get(f"/console/documents/{doc_id}").text


_HREF = re.compile(r'href="([^"]+)"')


def test_no_dead_end_from_gedeeld_or_the_document_page(session_factory):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id)

    c = _app(session_factory)
    _login(c, "ontvanger")
    pages = [c.get("/console/gedeeld").text,
            c.get(f"/console/documents/{doc_id}").text]
    hrefs = {m for page in pages for m in _HREF.findall(page)
            if not m.startswith("/console/static") and m != "/console/logout"
            and m != "https://github.com/MWest2020/wordsworth/blob/main/docs/index.md"}  # off-site: the docs
    assert hrefs
    for href in hrefs:
        assert c.get(href).status_code < 400, href


_STILL_CLOSED = [
    ("GET", "/console"), ("GET", "/console/documents"),
    ("GET", "/console/dossier?dossier=x"), ("GET", "/console/search?q=x&dossier=x"),
    ("GET", "/console/topics"), ("GET", "/console/feedback"), ("GET", "/console/roles"),
]


@pytest.mark.parametrize("method,path", _STILL_CLOSED, ids=lambda v: str(v))
def test_nothing_else_is_opened_for_a_console_route(session_factory, method, path):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id)
    c = _app(session_factory)
    _login(c, "ontvanger")
    assert c.request(method, path).status_code == 403, path


def test_nothing_else_is_opened_for_an_api_route(session_factory):
    doc_id = _doc(session_factory, "shared.pdf")
    _issue(session_factory, doc_id)
    from wordsworth.generator import DeterministicGenerator

    api = TestClient(create_app(
        session_factory=session_factory, api_keys=KEYS, corpus_read_labels=["lezer"],
        grant_store_factory=lambda s: PostgresGrantStore(s),
        generator=DeterministicGenerator()))
    key = next(k for k, v in KEYS.items() if v == "ontvanger")
    headers = {"X-API-Key": key}
    assert api.get(f"/documents/{doc_id}/anonymized",
                   headers=headers).status_code == 403
    assert api.get("/export/anonymized.zip", headers=headers).status_code == 403
    assert api.post(f"/dossiers/{uuid4()}/summaries",
                    headers=headers).status_code == 403


def test_the_403_page_links_gedeeld(session_factory):
    c = _app(session_factory)
    _login(c, "derde")
    r = c.get("/console", headers={"Accept": "text/html"})
    assert r.status_code == 403
    assert "/console/gedeeld" in r.text


def test_gedeeld_declares_no_gate(session_factory):
    from route_inventory import collect_routes, gate_name

    app = create_app(session_factory=session_factory, api_keys=KEYS,
                     corpus_read_labels=["lezer"],
                     grant_store_factory=lambda s: PostgresGrantStore(s))
    found = collect_routes(app)[("GET", "/console/gedeeld")]
    assert gate_name(found) is None
