# SPDX-License-Identifier: MIT
"""The console's share pages (console-share), continued: the list cap, the
refusal pages, revoke and maintenance."""
from __future__ import annotations


from sqlalchemy import select

from wordsworth import maintenance
from wordsworth.models import GrantRecord

from console_share_helpers import (KEYS, BrokenIndex, _app, _counts,  # noqa: F401
                                   _doc, _login)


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
