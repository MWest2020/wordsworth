# SPDX-License-Identifier: MIT
"""Helpers shared by the console-share tests of `shares.py`."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from wordsworth import dossiers, shares
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import DocumentText, GrantRecord, KeyLifecycleEvent
from wordsworth.pipeline import register

LATER = datetime.now(timezone.utc) + timedelta(days=30)


def _doc(s, dossier, name, index=None, topics=()):
    d = register(s, f"documents/{name}", filename=name)
    s.merge(DocumentText(document_id=d.id, anonymized_text="woord"))
    dos = dossiers.ensure(s, dossier)
    dossiers.add(s, dos.id, d.id, actor="test")
    if index is not None:
        index.index(str(d.id), "woord", d.object_key, dossiers=[str(dos.id)],
                    topics=[str(t) for t in topics])
    s.flush()
    return d


def _share(s, scope, recipient="ontvanger", **kw):
    kw.setdefault("expires_at", LATER)
    kw.setdefault("actor", "mark")
    if "role" not in kw:
        kw.setdefault("ppl", 0)
    return shares.share(s, PostgresGrantStore(s), PostgresKeyLifecycleAudit(s),
                        scope, recipient, **kw)


def _counts(s):
    grants = s.execute(select(func.count()).select_from(GrantRecord)).scalar_one()
    events = dict(s.execute(select(KeyLifecycleEvent.action, func.count())
                            .group_by(KeyLifecycleEvent.action)).all())
    return grants, events
