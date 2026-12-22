# SPDX-License-Identifier: MIT
"""``shares.share`` (console-share, tasks.md section 1): a share is a batch of
ordinary grants under one ``share_id``, issued through ``issue_grant``; every
refusal comes before the first write.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from wordsworth import dossiers, shares
from wordsworth.deletion import delete_document
from wordsworth.models import GrantRecord, Role, Topic
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.pii_categories import types_for_ppl
from wordsworth.search_index import InMemoryIndex, SearchUnavailable

from shares_support import LATER, _counts, _doc, _share  # noqa: F401




def test_a_document_share_is_one_grant_with_a_share_id_and_one_event(session_factory):
    with session_factory() as s:
        d = _doc(s, "d", "a.pdf")
        result = _share(s, ("document", str(d.id)), ppl=1)
        s.commit()
        rows = s.execute(select(GrantRecord)).scalars().all()
        assert [r.share_id for r in rows] == [result.share_id]
        assert rows[0].document_id == d.id and rows[0].expires_at is not None
        assert sorted(rows[0].allowed_types) == sorted(types_for_ppl(1))
        assert _counts(s)[1].get("grant_issued") == 1

def test_a_dossier_share_is_every_live_member_and_nothing_hidden(session_factory):
    with session_factory() as s:
        live = [_doc(s, "d", f"{n}.pdf") for n in range(3)]
        gone = _doc(s, "d", "weg.pdf")
        copy = _doc(s, "d", "kopie.pdf")
        delete_document(s, gone.id, InMemoryObjectStore(), InMemoryIndex(), actor="t")
        copy.superseded_by = live[0].id   # what supersession sets on a copy
        result = _share(s, ("dossier", "d"))
        s.commit()
        assert sorted(map(str, result.document_ids)) == sorted(str(d.id) for d in live)
        assert _counts(s) [0] == 3

def test_a_topic_share_is_its_live_members_from_the_index(session_factory):
    index = InMemoryIndex()
    topic_id = uuid4()
    with session_factory() as s:
        inside = _doc(s, "d", "in.pdf", index, topics=[topic_id])
        _doc(s, "d", "out.pdf", index)
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "d").id,
                    computed_name="t", document_count=1))
        s.flush()
        result = _share(s, ("topic", str(topic_id)), index=index)
        assert result.document_ids == [inside.id]

def test_a_topic_read_at_its_limit_is_refused(session_factory):
    index = InMemoryIndex()
    topic_id = uuid4()
    with session_factory() as s:
        _doc(s, "d", "a.pdf", index, topics=[topic_id])
        _doc(s, "d", "b.pdf", index, topics=[topic_id])
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "d").id,
                    computed_name="t", document_count=2))
        s.flush()
        with pytest.raises(shares.ShareError, match="incomplete"):
            _share(s, ("topic", str(topic_id)), index=index, topic_limit=2)
        assert _counts(s)[0] == 0

def test_an_unreachable_index_shares_nothing(session_factory):
    class _Down(InMemoryIndex):
        def documents_in(self, *a, **kw):
            raise SearchUnavailable("down")

    topic_id = uuid4()
    with session_factory() as s:
        _doc(s, "d", "a.pdf")
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "d").id,
                    computed_name="t", document_count=1))
        s.flush()
        with pytest.raises(SearchUnavailable):
            _share(s, ("topic", str(topic_id)), index=_Down())
        assert _counts(s) == (0, {})

@pytest.mark.parametrize("kw, match", [
    (dict(recipient="  "), "recipient"),
    (dict(ppl=1, role="lezer"), "exactly one"),
    (dict(ppl=None), "exactly one"),
    (dict(ppl=4), "0..3"),
    (dict(role="bestaat-niet", ppl=None), "unknown role"),
    (dict(role="uit", ppl=None), "switched off"),
    (dict(role="beheerder", ppl=None), "cannot be shared"),
    (dict(expires_at=None), "expiry"),
    (dict(expires_at=datetime.now() + timedelta(days=1)), "timezone"),
    (dict(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)), "future"),
])
def test_every_refusal_writes_nothing(session_factory, kw, match):
    with session_factory() as s:
        d = _doc(s, "d", "a.pdf")
        s.add(Role(name="uit", active=False, allowed_types=[], created_by="t"))
        s.flush()
        recipient = kw.pop("recipient", "ontvanger")
        with pytest.raises(shares.ShareError, match=match):
            _share(s, ("document", str(d.id)), recipient, **kw)
        assert _counts(s) == (0, {})

@pytest.mark.parametrize("scope", [("document", "00000000-0000-0000-0000-000000000001"),
                                   ("dossier", "bestaat-niet"),
                                   ("topic", "00000000-0000-0000-0000-000000000002")])
def test_an_unknown_scope_is_refused(session_factory, scope):
    with session_factory() as s:
        with pytest.raises(shares.ShareError, match="unknown"):
            _share(s, scope, index=InMemoryIndex())
        assert _counts(s) == (0, {})

def test_a_scope_with_no_live_document_is_refused(session_factory):
    with session_factory() as s:
        d = _doc(s, "d", "a.pdf")
        delete_document(s, d.id, InMemoryObjectStore(), InMemoryIndex(), actor="t")
        with pytest.raises(shares.ShareError, match="no live document"):
            _share(s, ("dossier", "d"))
        assert _counts(s)[0] == 0

def test_a_role_share_stores_the_role_with_no_types(session_factory):
    with session_factory() as s:
        d = _doc(s, "d", "a.pdf")
        s.add(Role(name="lezer", active=True, allowed_types=["PERSON"], created_by="t"))
        s.flush()
        _share(s, ("document", str(d.id)), role="lezer", ppl=None)
        row = s.execute(select(GrantRecord)).scalar_one()
        assert row.role == "lezer" and list(row.allowed_types) == []
