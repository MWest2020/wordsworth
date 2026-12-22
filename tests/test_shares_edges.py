# SPDX-License-Identifier: MIT
"""``shares.py`` edges (console-share tasks.md section 1): all or nothing on a
real Postgres session, a dossier past the console's 200-row cap, a stale
index entry, and the listing cap.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from wordsworth import dossiers, shares
from wordsworth.deletion import delete_document
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import DocumentText, GrantRecord, KeyLifecycleEvent, Topic
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.pipeline import register
from wordsworth.search_index import InMemoryIndex

LATER = datetime.now(timezone.utc) + timedelta(days=30)


def _docs(s, n, index=None, topic=None):
    dos = dossiers.ensure(s, "d")
    out = []
    for i in range(n):
        d = register(s, f"documents/{uuid4().hex}", filename=f"{i}.pdf")
        s.merge(DocumentText(document_id=d.id, anonymized_text="woord"))
        dossiers.add(s, dos.id, d.id, actor="t")
        if index is not None:
            index.index(str(d.id), "woord", d.object_key, dossiers=[str(dos.id)],
                        topics=[str(topic)] if topic else [])
        out.append(d)
    s.flush()
    return out


def _share(s, scope, **kw):
    return shares.share(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s), scope,
                        "ontvanger", ppl=0, expires_at=LATER, actor="mark", **kw)


def _rows(s):
    return (s.execute(select(func.count()).select_from(GrantRecord)).scalar_one(),
            s.execute(select(func.count()).select_from(KeyLifecycleEvent)
                      .where(KeyLifecycleEvent.action == "grant_issued")).scalar_one())


def test_a_failure_on_the_third_grant_leaves_nothing(session_factory, monkeypatch):
    with session_factory() as s:
        _docs(s, 4)
        s.commit()
    real = shares.issue_grant
    calls = []

    def failing(*a, **kw):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("store down")
        return real(*a, **kw)

    monkeypatch.setattr(shares, "issue_grant", failing)
    with session_factory() as s:
        with pytest.raises(RuntimeError):
            _share(s, ("dossier", "d"))
        s.rollback()
    with session_factory() as s:
        assert _rows(s) == (0, 0)


def test_a_dossier_past_two_hundred_documents_is_shared_whole(session_factory):
    with session_factory() as s:
        _docs(s, 201)
        result = _share(s, ("dossier", "d"))
        assert len(result.document_ids) == 201
        assert _rows(s) == (201, 201)


def test_a_stale_index_entry_for_a_deleted_document_issues_nothing(session_factory):
    index = InMemoryIndex()
    topic_id = uuid4()
    with session_factory() as s:
        keep, gone = _docs(s, 2, index=index, topic=topic_id)
        s.add(Topic(id=topic_id, dossier_id=dossiers.ensure(s, "d").id,
                    computed_name="t", document_count=2))
        # Deleted through another index: this one keeps a stale entry.
        delete_document(s, gone.id, InMemoryObjectStore(), InMemoryIndex(), actor="t")
        s.flush()
        assert any(d.document_id == str(gone.id) for d in index.documents_in(
            str(dossiers.ensure(s, "d").id)))
        assert _share(s, ("topic", str(topic_id)), index=index).document_ids == [keep.id]


def test_the_listing_shows_two_hundred_and_counts_all(session_factory):
    with session_factory() as s:
        (d,) = _docs(s, 1)
        store = PostgresGrantStore(s)
        for i in range(201):
            g = store.issue("ontvanger", [], "mark", document_id=d.id, expires_at=LATER)
            s.get(GrantRecord, g.grant_id).share_id = f"s{i:03d}"
        s.flush()
        rows, total = shares.listing(s)
        assert (len(rows), total) == (200, 201)
