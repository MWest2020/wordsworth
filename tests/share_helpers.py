# SPDX-License-Identifier: MIT
"""Shared setup for the console-share-service tests."""
from __future__ import annotations

from wordsworth import audit
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import Document, Dossier, DossierDocument, Topic

_seq = 0


def _next() -> int:
    global _seq
    _seq += 1
    return _seq


def doc(session, state: str = "registered", domain: str | None = None,
       filename: str | None = None) -> Document:
    """A document with a proper audit trail, live unless ``state`` says
    otherwise (``console_data.hidden_condition`` reads the latest record)."""
    n = _next()
    d = Document(object_key=f"documents/{n:08x}" + "0" * 24, filename=filename)
    session.add(d)
    session.flush()
    payload = {"domain": domain} if domain else {}
    audit.append(session, document_id=d.id, from_state=None, to_state=state,
                 step="register", payload=payload)
    return d


def supersede(session, old: Document, new: Document) -> None:
    old.superseded_by = new.id
    session.flush()


def dossier(session, name: str | None = None) -> Dossier:
    d = Dossier(name=name or f"dossier-{_next()}")
    session.add(d)
    session.flush()
    return d


def member(session, dossier_id, document_id) -> None:
    session.add(DossierDocument(dossier_id=dossier_id, document_id=document_id))
    session.flush()


def topic(session, dossier_id) -> Topic:
    t = Topic(dossier_id=dossier_id, computed_name=f"topic-{_next()}")
    session.add(t)
    session.flush()
    return t


def store(session) -> PostgresGrantStore:
    return PostgresGrantStore(session)


def key_audit(session) -> PostgresKeyLifecycleAudit:
    return PostgresKeyLifecycleAudit(session)
