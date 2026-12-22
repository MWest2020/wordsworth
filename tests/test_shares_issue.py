# SPDX-License-Identifier: MIT
"""``shares.share``: one grant per live document, under one share id
(console-share-service, task 1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from share_helpers import doc, dossier, key_audit, member, store, supersede, topic
from wordsworth.models import GrantRecord
from wordsworth.search_index import InMemoryIndex
from wordsworth.shares import DOCUMENT, DOSSIER, TOPIC, Scope, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


def _grants_of(session, share_id):
    return list(session.execute(
        select(GrantRecord).where(GrantRecord.share_id == share_id)).scalars())


def test_document_scope_issues_one_grant(session):
    d = doc(session, domain="justitie")
    result = share(session, store(session), key_audit(session),
                   Scope(DOCUMENT, d.id), "ontvanger", ppl=1,
                   expires_at=FUTURE, actor="mark")
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert len(rows) == 1
    assert rows[0].document_id == d.id
    assert rows[0].domain == "justitie"
    events = key_audit(session).events()
    assert len([e for e in events if e["action"] == "grant_issued"]) == 1


def test_dossier_scope_issues_one_grant_per_live_document(session):
    ds = dossier(session)
    a, b = doc(session), doc(session)
    member(session, ds.id, a.id)
    member(session, ds.id, b.id)
    result = share(session, store(session), key_audit(session),
                   Scope(DOSSIER, ds.id), "ontvanger", role=None, ppl=2,
                   expires_at=FUTURE, actor="mark")
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert {r.document_id for r in rows} == {a.id, b.id}


def test_dossier_skips_deleted_and_superseded_members(session):
    ds = dossier(session)
    live, deleted, superseded, survivor = doc(session), doc(session, state="deleted"), doc(session), doc(session)
    supersede(session, superseded, survivor)
    for d in (live, deleted, superseded, survivor):
        member(session, ds.id, d.id)
    result = share(session, store(session), key_audit(session),
                   Scope(DOSSIER, ds.id), "ontvanger", ppl=1,
                   expires_at=FUTURE, actor="mark")
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert {r.document_id for r in rows} == {live.id, survivor.id}


def test_dossier_of_201_live_documents_issues_one_grant_each(session):
    ds = dossier(session)
    docs = [doc(session) for _ in range(201)]
    for d in docs:
        member(session, ds.id, d.id)
    result = share(session, store(session), key_audit(session),
                   Scope(DOSSIER, ds.id), "ontvanger", ppl=0,
                   expires_at=FUTURE, actor="mark")
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert len(rows) == 201


def test_topic_scope_reads_the_index(session):
    ds = dossier(session)
    a, b = doc(session), doc(session)
    member(session, ds.id, a.id)
    member(session, ds.id, b.id)
    t = topic(session, ds.id)
    idx = InMemoryIndex()
    idx.index(str(a.id), "text", "key-a", dossiers=[str(ds.id)], topics=[str(t.id)])
    idx.index(str(b.id), "text", "key-b", dossiers=[str(ds.id)], topics=[])
    result = share(session, store(session), key_audit(session),
                   Scope(TOPIC, t.id), "ontvanger", ppl=1,
                   expires_at=FUTURE, actor="mark", index=idx)
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert {r.document_id for r in rows} == {a.id}


def test_topic_ignores_a_stale_index_entry_for_a_deleted_document(session):
    ds = dossier(session)
    live, deleted = doc(session), doc(session, state="deleted")
    member(session, ds.id, live.id)
    member(session, ds.id, deleted.id)
    t = topic(session, ds.id)
    idx = InMemoryIndex()
    idx.index(str(live.id), "text", "key-a", dossiers=[str(ds.id)], topics=[str(t.id)])
    idx.index(str(deleted.id), "text", "key-b", dossiers=[str(ds.id)], topics=[str(t.id)])
    result = share(session, store(session), key_audit(session),
                   Scope(TOPIC, t.id), "ontvanger", ppl=1,
                   expires_at=FUTURE, actor="mark", index=idx)
    session.commit()
    rows = _grants_of(session, result.share_id)
    assert {r.document_id for r in rows} == {live.id}
