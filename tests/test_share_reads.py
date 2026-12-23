# SPDX-License-Identifier: MIT
"""``share_reads.listing`` and ``share_reads.get`` (console-share, task 0):
read-only grouping of ``GrantRecord.share_id``, never touching ``shares.py``."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from share_helpers import doc, key_audit, store
from wordsworth.shares import DOCUMENT, Scope, revoke, share
from wordsworth import share_reads

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


def _share(session, n=1, ppl=1, recipient="ontvanger"):
    docs = [doc(session) for _ in range(n)]
    result = share(session, store(session), key_audit(session),
                   Scope(DOCUMENT, docs[0].id), recipient, ppl=ppl,
                   expires_at=FUTURE, actor="mark")
    session.commit()
    return result.share_id, docs


def test_get_groups_recipient_actor_dates_level_and_counts(session):
    share_id, docs = _share(session, ppl=2, recipient="ontvanger")
    found = share_reads.get(session, share_id)
    assert found["recipient"] == "ontvanger"
    assert found["actor"] == "mark"
    assert found["ppl"] == 2 and found["role"] is None
    assert found["document_ids"] == [str(docs[0].id)]
    assert found["active"] == 1 and found["revoked"] == 0


def test_get_counts_a_revoked_grant_separately(session):
    share_id, _ = _share(session)
    revoke(session, store(session), key_audit(session), share_id, actor="mark")
    session.commit()
    found = share_reads.get(session, share_id)
    assert found["active"] == 0 and found["revoked"] == 1


def test_get_of_an_unknown_share_id_is_none(session):
    assert share_reads.get(session, "unknown-share-id") is None


def test_listing_groups_one_row_per_share(session):
    a, _ = _share(session)
    b, _ = _share(session)
    rows, total = share_reads.listing(session)
    assert total == 2
    assert {r["share_id"] for r in rows} == {a, b}


def test_listing_caps_at_200_with_201_shares(session):
    for _ in range(201):
        _share(session)
    rows, total = share_reads.listing(session)
    assert total == 201
    assert len(rows) == 200
