# SPDX-License-Identifier: MIT
"""``shares.share`` and the search index: down means nothing issued; a
topic read that might be cut off refuses too (console-share-service, task
1)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from share_helpers import doc, dossier, key_audit, member, store, topic
from wordsworth.models import GrantRecord
from wordsworth.search_index import SearchUnavailable
from wordsworth.shares import DOCUMENT, DOSSIER, TOPIC, Scope, ShareError, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


@dataclass
class _DownIndex:
    def documents_in(self, dossier, limit=10000):
        raise SearchUnavailable("index unreachable")


@dataclass
class _LimitedIndex:
    """Always returns exactly as many entries as asked for -- the stand-in
    for an index whose read may have been cut off at ``limit``."""

    topic_id: str
    entries: int = 0

    def documents_in(self, dossier, limit=10000):
        from wordsworth.search_index import IndexedDocument

        count = limit if self.entries == 0 else min(self.entries, limit)
        return [IndexedDocument(f"doc-{i}", "t", None, [self.topic_id])
                for i in range(count)]


def _grants_of(session, share_id):
    return list(session.execute(
        select(GrantRecord).where(GrantRecord.share_id == share_id)).scalars())


def _events(session):
    return key_audit(session).events()


def test_index_down_refuses_a_topic_share(session):
    ds = dossier(session)
    t = topic(session, ds.id)
    before = len(_events(session))
    with pytest.raises(SearchUnavailable):
        share(session, store(session), key_audit(session), Scope(TOPIC, t.id),
             "ontvanger", ppl=1, expires_at=FUTURE, actor="mark",
             index=_DownIndex())
    session.rollback()
    assert len(_events(session)) == before


def test_index_down_does_not_block_document_or_dossier_scope(session):
    ds = dossier(session)
    a, b = doc(session), doc(session)
    member(session, ds.id, b.id)
    down = _DownIndex()
    r1 = share(session, store(session), key_audit(session), Scope(DOCUMENT, a.id),
              "ontvanger", ppl=1, expires_at=FUTURE, actor="mark", index=down)
    r2 = share(session, store(session), key_audit(session), Scope(DOSSIER, ds.id),
              "ontvanger", ppl=1, expires_at=FUTURE, actor="mark", index=down)
    session.commit()
    assert len(_grants_of(session, r1.share_id)) == 1
    assert len(_grants_of(session, r2.share_id)) == 1


def test_a_topic_read_at_exactly_the_limit_is_refused(session):
    ds = dossier(session)
    t = topic(session, ds.id)
    idx = _LimitedIndex(topic_id=str(t.id))
    before = len(_events(session))
    with pytest.raises(ShareError, match="cut off"):
        share(session, store(session), key_audit(session), Scope(TOPIC, t.id),
             "ontvanger", ppl=1, expires_at=FUTURE, actor="mark", index=idx)
    assert len(_events(session)) == before
