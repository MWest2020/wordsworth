# SPDX-License-Identifier: MIT
"""``shares.share`` is all or nothing: a failure partway through leaves no
grant row and no audit event once the caller rolls back
(console-share-service, task 1). Needs the durable store and audit stream --
the in-memory doubles have no transaction to roll back."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from share_helpers import doc, dossier, key_audit, member, store
from wordsworth.models import GrantRecord
from wordsworth.shares import DOSSIER, Scope, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


class _FailsOnThirdDocument:
    """Wraps a real `GrantStore`; its third `issue` call fails after the
    first two have already written their rows -- the scenario `share` must
    leave nothing of once the caller rolls back."""

    def __init__(self, real):
        self._real = real
        self.calls = 0

    def issue(self, *args, **kwargs):
        self.calls += 1
        if self.calls == 3:
            raise RuntimeError("simulated failure on the third document")
        return self._real.issue(*args, **kwargs)

    def get(self, grant_id):
        return self._real.get(grant_id)

    def revoke(self, grant_id, actor):
        return self._real.revoke(grant_id, actor)


def test_a_failure_partway_through_leaves_nothing_after_rollback(session):
    ds = dossier(session)
    docs = [doc(session) for _ in range(4)]
    for d in docs:
        member(session, ds.id, d.id)
    failing = _FailsOnThirdDocument(store(session))

    with pytest.raises(RuntimeError, match="simulated failure"):
        share(session, failing, key_audit(session), Scope(DOSSIER, ds.id),
             "ontvanger", ppl=1, expires_at=FUTURE, actor="mark")
    session.rollback()

    assert failing.calls == 3
    assert session.execute(select(GrantRecord)).first() is None
    assert key_audit(session).events() == []
