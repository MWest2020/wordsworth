# SPDX-License-Identifier: MIT
"""The console's share pages (console-share): the gate, the form, the result
page -- all through the same gate, issue function and audit as `POST /grants`."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from wordsworth.models import Dossier, DossierDocument, GrantRecord

from console_share_helpers import (KEYS, BrokenIndex, _app, _counts,  # noqa: F401
                                   _doc, _login)

ROUTES = [
    ("GET", "/console/share?document={doc}"), ("POST", "/console/share"),
    ("GET", "/console/shares"), ("GET", "/console/shares/x"),
    ("POST", "/console/shares/x/revoke"),
]


@pytest.mark.parametrize("method,path", ROUTES)
def test_a_non_issuer_is_refused_on_every_route(session_factory, method, path):
    doc_id = _doc(session_factory)
    before = _counts(session_factory)
    data = {"document": str(doc_id), "recipient": "x"} if method == "POST" else None
    for label in ("lezer", "beheerder"):  # on the read list, and the admin role
        c = _app(session_factory)
        _login(c, label)
        resp = c.request(method, path.format(doc=doc_id), data=data)
        assert resp.status_code == 403, (label, resp.text)
    assert _counts(session_factory) == before


def test_an_empty_issuer_list_refuses_everybody(session_factory):
    doc_id = _doc(session_factory)
    c = _app(session_factory, grant_issuer_labels=[])
    _login(c, "uitgever")
    resp = c.get(f"/console/share?document={doc_id}")
    assert resp.status_code == 403


def test_delen_is_offered_only_to_an_issuer(session_factory):
    doc_id = _doc(session_factory)
    issuer = _app(session_factory, corpus_read_labels=["lezer", "uitgever"])
    _login(issuer, "uitgever")
    page = issuer.get(f"/console/documents/{doc_id}").text
    assert "Delen" in page

    reader = _app(session_factory)
    _login(reader, "lezer")
    page = reader.get(f"/console/documents/{doc_id}").text
    assert "Delen" not in page


def test_the_existing_grant_admin_tests_still_green(session_factory):
    """Sanity: `gates.grant_admin` still refuses exactly as `POST /grants` did
    (read_gate.Gate.allows is additive, __call__'s contract is unchanged)."""
    c = _app(session_factory)
    _login(c, "lezer")
    resp = c.post("/grants", json={"recipient": "x", "allowed_types": ["PERSON"]},
                  headers={"X-API-Key": "s3cret-lezer"})
    assert resp.status_code == 403


def test_posting_with_only_a_recipient_defaults_ppl_0_and_30_days(session_factory):
    doc_id = _doc(session_factory)
    c = _app(session_factory)
    _login(c, "uitgever")
    resp = c.post("/console/share",
                  data={"document": str(doc_id), "recipient": "ontvanger"})
    assert resp.status_code == 303
    with session_factory() as s:
        row = s.execute(select(GrantRecord)
                        .where(GrantRecord.document_id == doc_id)).scalars().one()
        assert row.allowed_types == []
        delta = row.expires_at - datetime.now(timezone.utc)
        assert timedelta(days=29) < delta < timedelta(days=31)


def test_result_page_links_console_page_and_pdf_only_with_a_boxmap(session_factory):
    from wordsworth.models import BoxMap

    with_pdf = _doc(session_factory, "a.pdf")
    without_pdf = _doc(session_factory, "b.pdf")
    with session_factory() as s:
        s.add(BoxMap(document_id=with_pdf, boxmap_hash="h", boxes=[]))
        s.commit()
        ds = Dossier(name="dossier-1")
        s.add(ds)
        s.flush()
        s.add_all([DossierDocument(dossier_id=ds.id, document_id=with_pdf),
                  DossierDocument(dossier_id=ds.id, document_id=without_pdf)])
        s.commit()
        dossier_name = ds.name

    c = _app(session_factory)
    _login(c, "uitgever")
    resp = c.post("/console/share",
                  data={"dossier": dossier_name, "recipient": "ontvanger"})
    assert resp.status_code == 303
    page = c.get(resp.headers["location"]).text
    assert f"/documents/{with_pdf}/redacted.pdf" in page
    assert "nog geen geanonimiseerde PDF" in page


def test_index_down_is_a_503_html_page_with_the_form(session_factory):
    ds = Dossier(name="")
    with session_factory() as s:
        ds = Dossier(name="topic-dossier")
        s.add(ds)
        s.flush()
        from wordsworth.models import Topic

        t = Topic(dossier_id=ds.id, computed_name="x")
        s.add(t)
        s.commit()
        topic_id = t.id

    c = _app(session_factory, search_index=BrokenIndex())
    _login(c, "uitgever")
    resp = c.get(f"/console/share?topic={topic_id}", headers={"Accept": "text/html"})
    assert resp.status_code == 503
    assert "text/html" in resp.headers["content-type"]
    assert "zoekindex" in resp.text
    assert "<form" in resp.text


def test_no_filename_appears_anywhere_in_the_share_flow(session_factory):
    doc_id = _doc(session_factory, "jan-jansen-besluit.pdf")
    c = _app(session_factory)
    _login(c, "uitgever")
    form = c.get(f"/console/share?document={doc_id}").text
    assert "jan-jansen-besluit" not in form
    assert "document " in form

    resp = c.post("/console/share",
                  data={"document": str(doc_id), "recipient": "ontvanger"})
    result = c.get(resp.headers["location"]).text
    assert "jan-jansen-besluit" not in result
    listing = c.get("/console/shares").text
    assert "jan-jansen-besluit" not in listing
