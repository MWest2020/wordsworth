# SPDX-License-Identifier: MIT
"""``shares.revoke`` locks the share's grant rows `FOR UPDATE` before
revoking any of them, so two revokes at once write one event per grant and
never two (console-share-service, task 1; docs/reference/lock-order.md,
"The second chain: key lifecycle")."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from race_setup import run, wait_for_a_lock_waiter
from share_helpers import doc, dossier, key_audit, member, store
from wordsworth.grants import REVOKED
from wordsworth.models import GrantRecord
from wordsworth.shares import DOSSIER, Scope, _share_rows_query, revoke, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


def test_the_query_carries_for_update():
    compiled = str(_share_rows_query("x"))
    assert "FOR UPDATE" in compiled


def test_two_revokes_at_once_write_one_event_per_grant(session_factory):
    with session_factory() as s:
        ds = dossier(s)
        a, b = doc(s), doc(s)
        member(s, ds.id, a.id)
        member(s, ds.id, b.id)
        result = share(s, store(s), key_audit(s), Scope(DOSSIER, ds.id),
                       "ontvanger", ppl=1, expires_at=FUTURE, actor="mark")
        s.commit()
        share_id = result.share_id

    errors, counts = {}, {}

    def second_revoke():
        with session_factory() as s2:
            counts["second"] = revoke(s2, store(s2), key_audit(s2), share_id,
                                      actor="second")
            s2.commit()

    with session_factory() as first:
        counts["first"] = revoke(first, store(first), key_audit(first), share_id,
                                 actor="first")
        worker = run(errors, "second", second_revoke)
        wait_for_a_lock_waiter(session_factory)
        first.commit()
    worker.join(30)

    assert not errors, errors
    assert counts["first"] == 2
    assert counts["second"] == 0

    with session_factory() as s:
        rows = s.execute(
            select(GrantRecord).where(GrantRecord.share_id == share_id)).scalars()
        assert all(r.status == REVOKED for r in rows)
        events = [e for e in key_audit(s).events() if e["action"] == "grant_revoked"]
        assert len(events) == 2
