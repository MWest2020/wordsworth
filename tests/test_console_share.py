# SPDX-License-Identifier: MIT
"""Sharing from the console (console-share, tasks.md sections 2 and 3): the five
routes behind the grant-admin gate and nothing else, and the whole flow as the
issuer and as the recipient; maintenance and the index. Refusals are asserted
as callers without the right.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

import re
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from wordsworth import dossiers, maintenance
from wordsworth.models import GrantRecord, Topic
from wordsworth.search_index import InMemoryIndex, SearchUnavailable

from console_share_support import (FILENAME, KEYS, _app, _as, _beheerder,  # noqa: F401
                                   _docs, _grants)




ROUTES = [("GET", "/console/share?dossier=gm", None),
          ("POST", "/console/share", {"dossier": "gm", "recipient": "ontvanger",
                                       "ppl": "0"}),
          ("GET", "/console/shares", None),
          ("GET", "/console/shares/x", None),
          ("POST", "/console/shares/x/revoke", {})]

@pytest.mark.parametrize("who", ["lezer", "beheer"])
@pytest.mark.parametrize("method, path, data", ROUTES)
def test_every_share_route_refuses_a_non_issuer(session_factory, who, method, path,
                                               data):
    _docs(session_factory)
    _beheerder(session_factory)                 # 'beheer' holds the admin ROLE
    c = _as(_app(session_factory), who)
    before = _grants(session_factory)
    r = c.request(method, path, data=data)
    assert r.status_code == 403, (who, path)
    assert _grants(session_factory) == before


def test_an_empty_issuer_list_refuses_everybody(session_factory):
    _docs(session_factory)
    c = _as(_app(session_factory, issuers=()), "mark")
    assert c.get("/console/share?dossier=gm").status_code == 403
    assert c.post("/console/share", data={"dossier": "gm", "recipient": "x",
                                          "ppl": "0"}).status_code == 403
    assert _grants(session_factory) == 0


def test_delen_shows_only_for_an_issuer(session_factory):
    doc = _docs(session_factory, 1)[0]
    c = _app(session_factory)
    assert "/console/share?document=" in _as(c, "mark").get(
        f"/console/documents/{doc}").text
    assert "/console/share?" not in _as(c, "lezer").get(f"/console/documents/{doc}").text
    assert "/console/share?" not in _as(c, "lezer").get("/console/dossier?dossier=gm").text


def test_a_grant_admin_refusal_does_not_say_read_list(session_factory):
    c = _as(_app(session_factory), "lezer")
    r = c.get("/console/shares", headers={"Accept": "text/html"})
    assert r.status_code == 403
    assert "niet op de leeslijst" not in r.text


def test_share_a_dossier_open_as_recipient_then_revoke(session_factory):
    ids = _docs(session_factory, 2)
    c = _app(session_factory)
    _as(c, "mark")
    form = c.get("/console/share?dossier=gm")
    assert form.status_code == 200 and "gm" in form.text
    r = c.post("/console/share", data={"dossier": "gm", "recipient": "ontvanger",
                                       "ppl": "1"})
    assert r.status_code == 303
    result_url = r.headers["location"]
    share_id = result_url.rsplit("/", 1)[1]
    page = c.get(result_url).text
    assert FILENAME not in page and "document " in page
    links = re.findall(r'href="(/console/documents/[0-9a-f-]+)"', page)
    assert sorted(links) == sorted(f"/console/documents/{d}" for d in ids)
    assert share_id in c.get("/console/shares").text
    assert _grants(session_factory) == 2

    _as(c, "ontvanger")
    assert c.get(links[0]).status_code == 200
    assert c.get("/console/share?dossier=gm").status_code == 403

    _as(c, "mark")
    assert c.post(f"/console/shares/{share_id}/revoke").status_code == 303
    _as(c, "ontvanger")
    assert c.get(links[0]).status_code == 403


def test_a_refused_share_keeps_the_form_and_issues_nothing(session_factory):
    _docs(session_factory)
    c = _as(_app(session_factory), "mark")
    r = c.post("/console/share", data={"dossier": "gm", "recipient": "ontvanger",
                                       "ppl": "0", "expires_at": "2020-01-01T00:00:00+00:00"})
    assert r.status_code == 200 and "future" in r.text and "ontvanger" in r.text
    assert _grants(session_factory) == 0


def test_an_unknown_share_is_404(session_factory):
    c = _as(_app(session_factory), "mark")
    assert c.get("/console/shares/bestaat-niet").status_code == 404


def test_maintenance_pauses_issuing_and_revoking(session_factory):
    _docs(session_factory)
    c = _as(_app(session_factory), "mark")
    sid = c.post("/console/share", data={"dossier": "gm", "recipient": "ontvanger",
                                         "ppl": "0"}).headers["location"].rsplit("/", 1)[1]
    with session_factory() as s:
        maintenance.switch_on(s, actor="mark")
        s.commit()
    assert c.post("/console/share", data={"dossier": "gm", "recipient": "x",
                                          "ppl": "0"}).status_code == 503
    assert c.post(f"/console/shares/{sid}/revoke").status_code == 503
    with session_factory() as s:
        assert s.execute(select(func.count()).select_from(GrantRecord)
                         .where(GrantRecord.status == "active")).scalar_one() == 2


def test_an_unreachable_index_answers_503_and_shares_nothing(session_factory):
    class _Down(InMemoryIndex):
        def documents_in(self, *a, **kw):
            raise SearchUnavailable("down")

    topic_id = uuid4()
    _docs(session_factory, 1)
    with session_factory() as s:
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "gm").id,
                    computed_name="t", document_count=1))
        s.commit()
    c = _as(_app(session_factory, index=_Down()), "mark")
    r = c.post("/console/share", data={"topic": str(topic_id), "recipient": "ontvanger",
                                       "ppl": "0"})
    assert r.status_code == 503 and "niets gedeeld" in r.text
    assert _grants(session_factory) == 0


def test_a_topic_share_from_the_index(session_factory):
    index = InMemoryIndex()
    topic_id = uuid4()
    _docs(session_factory, 2, index=index, topic=topic_id)
    with session_factory() as s:
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "gm").id,
                    computed_name="t", document_count=2))
        s.commit()
    c = _as(_app(session_factory, index=index), "mark")
    r = c.post("/console/share", data={"topic": str(topic_id), "recipient": "ontvanger",
                                       "ppl": "0"})
    assert r.status_code == 303
    assert _grants(session_factory) == 2
