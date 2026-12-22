# SPDX-License-Identifier: MIT
"""The share pages (console-share, tasks.md section 3): defaults, the result
page's links, no value on any page, the refusal text.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations


import pytest
from sqlalchemy import select

from wordsworth.models import BoxMap, GrantRecord
from wordsworth.pii_categories import types_for_ppl

from console_share_support import (FILENAME, KEYS, _app, _as, _beheerder,  # noqa: F401
                                   _docs, _grants)





def test_only_a_recipient_gives_ppl_0_and_thirty_days(session_factory):
    from datetime import datetime, timedelta, timezone
    _docs(session_factory, 1)
    c = _as(_app(session_factory), "mark")
    assert c.post("/console/share", data={"dossier": "gm",
                                          "recipient": "ontvanger"}).status_code == 303
    with session_factory() as s:
        g = s.execute(select(GrantRecord)).scalar_one()
        assert sorted(g.allowed_types) == sorted(types_for_ppl(0))
        left = g.expires_at - datetime.now(timezone.utc)
        assert timedelta(days=29, hours=23) < left <= timedelta(days=30)


def test_the_pdf_link_only_where_a_box_map_exists(session_factory):
    with_map, without = _docs(session_factory, 2)
    with session_factory() as s:
        s.add(BoxMap(document_id=with_map, boxes=[], lists_hash="h", boxmap_hash="b"))
        s.commit()
    c = _as(_app(session_factory), "mark")
    page = c.get(c.post("/console/share", data={"dossier": "gm", "recipient": "o",
                                                "ppl": "0"}).headers["location"]).text
    assert f"/documents/{with_map}/redacted.pdf" in page
    assert f"/documents/{without}/redacted.pdf" not in page
    assert f"/console/documents/{without}" in page and "nog geen gelakte PDF" in page


def test_no_filename_or_value_on_any_share_page(session_factory):
    doc = _docs(session_factory, 1)[0]
    c = _as(_app(session_factory), "mark")
    pages = [c.get(f"/console/share?document={doc}")]
    r = c.post("/console/share", data={"document": str(doc), "recipient": "o", "ppl": "0"})
    pages += [c.get(r.headers["location"]), c.get("/console/shares"),
              c.post("/console/share", data={"document": str(doc), "recipient": "",
                                             "ppl": "0"})]
    for p in pages:
        assert FILENAME not in p.text and "aabbccdd" not in p.text
    assert "document " in pages[0].text and "document " in pages[1].text


@pytest.mark.parametrize("path", ["/console/share?dossier=gm", "/console/roles"])
def test_a_reader_who_may_not_issue_gets_the_issuer_refusal(session_factory, path):
    c = _as(_app(session_factory), "lezer")
    r = c.get(path, headers={"Accept": "text/html"})
    assert r.status_code == 403 and "text/html" in r.headers["content-type"]
    assert "lezer" in r.text and "niet delen" in r.text
    assert "leeslijst" not in r.text and "WORDSWORTH_CORPUS_READ_LABELS" not in r.text


def test_a_caller_off_the_read_list_still_gets_the_read_list_page(session_factory):
    c = _as(_app(session_factory), "ontvanger")
    r = c.get("/console", headers={"Accept": "text/html"})
    assert r.status_code == 403 and "leeslijst" in r.text
