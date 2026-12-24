# SPDX-License-Identifier: MIT
"""``shares.revoke``: every active grant of a share, one event each
(console-share-service, task 1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from share_helpers import doc, dossier, key_audit, member, store
from wordsworth.deletion import delete_document
from wordsworth.grants import REVOKED
from wordsworth.models import GrantRecord
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.search_index import InMemoryIndex
from wordsworth.shares import DOSSIER, Scope, ShareNotFound, revoke, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


def _share(session, ds):
    return share(session, store(session), key_audit(session), Scope(DOSSIER, ds.id),
                "ontvanger", ppl=1, expires_at=FUTURE, actor="mark")


def _revoked_events(session):
    return [e for e in key_audit(session).events() if e["action"] == "grant_revoked"]


def test_revoke_revokes_every_grant_of_the_share(session):
    ds = dossier(session)
    a, b = doc(session), doc(session)
    member(session, ds.id, a.id)
    member(session, ds.id, b.id)
    result = _share(session, ds)
    session.commit()

    count = revoke(session, store(session), key_audit(session), result.share_id,
                   actor="mark")
    session.commit()

    assert count == 2
    rows = session.execute(
        select(GrantRecord).where(GrantRecord.share_id == result.share_id)).scalars()
    assert all(r.status == REVOKED for r in rows)
    assert len(_revoked_events(session)) == 2


def test_a_second_revoke_returns_zero_and_writes_no_event(session):
    ds = dossier(session)
    member(session, ds.id, doc(session).id)
    result = _share(session, ds)
    session.commit()
    revoke(session, store(session), key_audit(session), result.share_id, actor="mark")
    session.commit()

    count = revoke(session, store(session), key_audit(session), result.share_id,
                   actor="mark")
    session.commit()

    assert count == 0
    assert len(_revoked_events(session)) == 1


def test_a_grant_of_another_share_and_one_without_a_share_stay_active(session):
    ds1, ds2 = dossier(session), dossier(session)
    member(session, ds1.id, doc(session).id)
    member(session, ds2.id, doc(session).id)
    other_share = _share(session, ds2)
    this_share = _share(session, ds1)
    plain = store(session).issue("ontvanger", ["PERSON"], actor="mark")
    session.commit()

    revoke(session, store(session), key_audit(session), this_share.share_id,
          actor="mark")
    session.commit()

    assert store(session).get(plain.grant_id).status != REVOKED
    other_rows = session.execute(
        select(GrantRecord).where(GrantRecord.share_id == other_share.share_id)
    ).scalars()
    assert all(r.status != REVOKED for r in other_rows)


def test_an_unknown_share_id_raises_not_found(session):
    with pytest.raises(ShareNotFound):
        revoke(session, store(session), key_audit(session), "nope", actor="mark")


def test_deleting_a_shared_document_needs_no_change_before_revoking(session):
    ds = dossier(session)
    a, b = doc(session), doc(session)
    member(session, ds.id, a.id)
    member(session, ds.id, b.id)
    result = _share(session, ds)
    session.commit()

    delete_document(session, a.id, InMemoryObjectStore(), InMemoryIndex(), actor="mark")
    session.commit()

    count = revoke(session, store(session), key_audit(session), result.share_id,
                   actor="mark")
    session.commit()
    assert count == 1  # a's grant row went with the deletion; only b's remains
