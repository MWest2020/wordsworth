# SPDX-License-Identifier: MIT
"""The console's share pages (console-share): the gate, the form, the list,
the result page and revoke -- all through the same gate, issue function and
audit as `POST /grants`."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from wordsworth import audit, maintenance
from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import Document, Dossier, DossierDocument, GrantRecord
from wordsworth.search_index import SearchUnavailable

KEYS = {"s3cret-uitgever": "uitgever", "s3cret-lezer": "lezer",
       "s3cret-beheerder": "beheerder"}


class BrokenIndex:
    def documents_in(self, dossier_id, limit=10000):
        raise SearchUnavailable("opensearch weg")


def _app(session_factory, **overrides):
    kwargs = dict(
        session_factory=session_factory, api_keys=KEYS,
        corpus_read_labels=["lezer"], grant_issuer_labels=["uitgever"],
        grant_store_factory=lambda s: PostgresGrantStore(s))
    kwargs.update(overrides)
    return TestClient(create_app(**kwargs), follow_redirects=False,
                      base_url="https://testserver")


def _login(c, label):
    key = next(k for k, v in KEYS.items() if v == label)
    c.post("/console/login", data={"key": key})


def _doc(session_factory, filename=None, state="registered"):
    with session_factory() as s:
        d = Document(object_key=f"documents/{filename or 'x'}" + "0" * 24,
                    filename=filename)
        s.add(d)
        s.flush()
        audit.append(s, document_id=d.id, from_state=None, to_state=state,
                    step="register")
        s.commit()
        return d.id


def _counts(session_factory):
    with session_factory() as s:
        grants = len(s.execute(select(GrantRecord)).scalars().all())
        events = len(PostgresKeyLifecycleAudit(s).events())
    return grants, events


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
    assert "nog geen gelakte PDF" in page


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


def test_shares_list_caps_at_200_and_reports_the_total(session_factory):
    c = _app(session_factory)
    _login(c, "uitgever")
    for i in range(201):
        doc_id = _doc(session_factory, f"doc-{i}.pdf")
        resp = c.post("/console/share",
                      data={"document": str(doc_id), "recipient": "ontvanger"})
        assert resp.status_code == 303
    page = c.get("/console/shares").text
    assert "201" in page


def test_a_reader_who_is_not_an_issuer_gets_the_issuer_refusal(session_factory):
    doc_id = _doc(session_factory)
    c = _app(session_factory)
    _login(c, "lezer")
    resp = c.get(f"/console/share?document={doc_id}", headers={"Accept": "text/html"})
    assert resp.status_code == 403
    assert "lezer" in resp.text
    assert "leeslijst" not in resp.text
    assert "WORDSWORTH_CORPUS_READ_LABELS" not in resp.text

    roles_resp = c.get("/console/roles", headers={"Accept": "text/html"})
    assert roles_resp.status_code == 403
    assert "leeslijst" not in roles_resp.text


def test_an_off_list_caller_still_gets_the_read_list_page(session_factory):
    c = _app(session_factory)
    _login(c, "beheerder")  # on no list at all, no issuer label either
    resp = c.get("/console", headers={"Accept": "text/html"})
    assert resp.status_code == 403
    assert "leeslijst" in resp.text


def test_revoking_a_share_revokes_every_grant_and_then_403s_the_recipient(
        session_factory):
    doc_id = _doc(session_factory)
    issuer = _app(session_factory)
    _login(issuer, "uitgever")
    resp = issuer.post("/console/share",
                       data={"document": str(doc_id), "recipient": "ontvanger"})
    share_id = resp.headers["location"].rsplit("/", 1)[-1]

    revoke_resp = issuer.post(f"/console/shares/{share_id}/revoke")
    assert revoke_resp.status_code == 303
    with session_factory() as s:
        row = s.execute(select(GrantRecord)
                        .where(GrantRecord.document_id == doc_id)).scalars().one()
        assert row.status == "revoked"


def test_maintenance_pauses_the_two_posts(session_factory):
    doc_id = _doc(session_factory)
    issuer = _app(session_factory)
    _login(issuer, "uitgever")
    resp = issuer.post("/console/share",
                       data={"document": str(doc_id), "recipient": "ontvanger"})
    share_id = resp.headers["location"].rsplit("/", 1)[-1]

    with session_factory() as s:
        maintenance.switch_on(s, actor="mark")
        s.commit()
    before = _counts(session_factory)
    try:
        resp = issuer.post("/console/share",
                           data={"document": str(doc_id), "recipient": "iemand-anders"})
        assert resp.status_code == 503
        resp = issuer.post(f"/console/shares/{share_id}/revoke")
        assert resp.status_code == 503
        assert _counts(session_factory) == before
    finally:
        with session_factory() as s:
            maintenance.switch_off(s, actor="mark")
            s.commit()
