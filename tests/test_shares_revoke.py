# SPDX-License-Identifier: MIT
"""``shares.revoke``, ``get`` and ``listing`` (console-share, tasks.md section 1):
revoking revokes a share once, under a row lock; a share is a snapshot.

DB-backed: runs against a real Postgres and skips locally without one.
"""
from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import func, select

from wordsworth import shares
from wordsworth.deletion import delete_document
from wordsworth.grants import ACTIVE, PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import GrantRecord
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.search_index import InMemoryIndex

from shares_support import LATER, _counts, _doc, _share  # noqa: F401


def test_revoking_twice_writes_each_event_once(session_factory):
    with session_factory() as s:
        for n in range(2):
            _doc(s, "d", f"{n}.pdf")
        sid = _share(s, ("dossier", "d")).share_id
        args = (s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s), sid, "mark")
        assert shares.revoke(*args) == 2
        assert shares.revoke(*args) == 0
        s.commit()
        assert _counts(s)[1].get("grant_revoked") == 2
        assert s.execute(select(func.count()).select_from(GrantRecord)
                         .where(GrantRecord.status == ACTIVE)).scalar_one() == 0

def test_an_unknown_share_cannot_be_revoked(session_factory):
    with session_factory() as s:
        with pytest.raises(shares.ShareError, match="unknown share"):
            shares.revoke(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s),
                          "nope", "mark")

def test_two_shares_of_the_same_documents_are_two_decisions(session_factory):
    with session_factory() as s:
        d = _doc(s, "d", "a.pdf")
        first = _share(s, ("document", str(d.id))).share_id
        second = _share(s, ("document", str(d.id))).share_id
        shares.revoke(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s), first, "mark")
        s.commit()
        assert shares.get(s, second).active == 1
        assert shares.get(s, first).revoked == 1

def test_deleting_a_shared_document_leaves_a_revocable_share(session_factory):
    with session_factory() as s:
        docs = [_doc(s, "d", f"{n}.pdf") for n in range(2)]
        sid = _share(s, ("dossier", "d")).share_id
        delete_document(s, docs[0].id, InMemoryObjectStore(), InMemoryIndex(), actor="t")
        assert shares.revoke(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s),
                             sid, "mark") == 1

def test_a_share_is_a_snapshot(session_factory):
    with session_factory() as s:
        _doc(s, "d", "a.pdf")
        sid = _share(s, ("dossier", "d")).share_id
        _doc(s, "d", "later.pdf")
        s.commit()
        assert len(shares.get(s, sid).document_ids) == 1

def test_listing_groups_per_share_newest_first(session_factory):
    with session_factory() as s:
        _doc(s, "d", "a.pdf")
        _doc(s, "d", "b.pdf")
        older = _share(s, ("dossier", "d")).share_id
        s.commit()
        newer = _share(s, ("dossier", "d"), recipient="ander").share_id
        s.commit()
        rows, total = shares.listing(s)
        assert total == 2 and [r.share_id for r in rows] == [newer, older]
        assert rows[0].active == 2 and rows[0].recipient == "ander"

def test_two_revokes_at_once_write_one_event_per_grant(session_factory):
    with session_factory() as s:
        for n in range(3):
            _doc(s, "d", f"{n}.pdf")
        sid = _share(s, ("dossier", "d")).share_id
        s.commit()
    results = []
    first_locked = threading.Event()

    def revoke(hold):
        with session_factory() as s:
            n = shares.revoke(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s),
                              sid, "mark")
            if hold:
                first_locked.set()
                time.sleep(1.0)      # the second revoke must wait for this commit
            s.commit()
            results.append(n)

    a = threading.Thread(target=revoke, args=(True,))
    a.start()
    first_locked.wait(10)
    b = threading.Thread(target=revoke, args=(False,))
    b.start()
    a.join(20)
    b.join(20)
    assert sorted(results) == [0, 3]
    with session_factory() as s:
        assert _counts(s)[1].get("grant_revoked") == 3
