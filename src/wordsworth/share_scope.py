# SPDX-License-Identifier: MIT
"""The live documents a share scope resolves to (console-share-service).

Split out of `shares.py` to keep that file under 200 lines (design.md, "Line
counts"). A scope never widens past what is live: a deleted or superseded
document is never in it, whatever kind of scope names it.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import console_data
from .models import Document, Dossier, DossierDocument, Topic
from .search_index import SearchIndex
from .shared_documents import neutral_label

DOCUMENT = "document"
TOPIC = "topic"
DOSSIER = "dossier"

#: The limit passed to `index.documents_in`. It returns at most this many
#: entries and does not say whether it cut off, so a result of exactly this
#: size is itself the signal -- see `_topic_documents`.
TOPIC_INDEX_LIMIT = 10000


class ScopeError(ValueError):
    """A scope that resolves to nothing a share may issue against."""


@dataclass(frozen=True)
class Scope:
    kind: str  # DOCUMENT | TOPIC | DOSSIER
    id: uuid.UUID


def _live_condition():
    states = console_data.latest_state_subquery()
    return states, console_data.hidden_condition(states.c.to_state,
                                                  Document.superseded_by)


def _live_dossier_members(session: Session, dossier_id: uuid.UUID) -> list[uuid.UUID]:
    states, hidden = _live_condition()
    rows = session.execute(
        select(Document.id)
        .join(DossierDocument, DossierDocument.document_id == Document.id)
        .outerjoin(states, states.c.document_id == Document.id)
        .where(DossierDocument.dossier_id == dossier_id, ~hidden)
    ).scalars().all()
    return list(rows)


def _document_documents(session: Session, document_id: uuid.UUID) -> list[uuid.UUID]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise ScopeError(f"unknown document: {neutral_label(None)}")
    states, hidden = _live_condition()
    live = session.execute(
        select(Document.id).outerjoin(states, states.c.document_id == Document.id)
        .where(Document.id == document_id, ~hidden)
    ).scalar_one_or_none()
    if live is None:
        raise ScopeError(f"no live document: {neutral_label(doc)}")
    return [document_id]


def _dossier_documents(session: Session, dossier_id: uuid.UUID) -> list[uuid.UUID]:
    if session.get(Dossier, dossier_id) is None:
        raise ScopeError("unknown dossier")
    docs = _live_dossier_members(session, dossier_id)
    if not docs:
        raise ScopeError("no live document in this dossier")
    return docs


def _topic_documents(session: Session, topic_id: uuid.UUID,
                     index: SearchIndex | None) -> list[uuid.UUID]:
    topic = session.get(Topic, topic_id)
    if topic is None:
        raise ScopeError("unknown topic")
    if index is None:
        raise ScopeError("a topic share needs a search index")
    entries = index.documents_in(str(topic.dossier_id), limit=TOPIC_INDEX_LIMIT)
    if len(entries) == TOPIC_INDEX_LIMIT:
        # `documents_in` does not say it cut off; a result exactly at the
        # limit might have lost members, so nothing is issued rather than
        # issuing an incomplete topic.
        raise ScopeError("topic index read may be cut off; nothing shared")
    in_topic = {uuid.UUID(e.document_id) for e in entries if str(topic.id) in e.topics}
    live = set(_live_dossier_members(session, topic.dossier_id))
    docs = [d for d in live if d in in_topic]
    if not docs:
        raise ScopeError("no live document in this topic")
    return docs


def resolve(session: Session, scope: Scope,
           index: SearchIndex | None) -> list[uuid.UUID]:
    """The live documents `scope` names, or `ScopeError` naming none."""
    if scope.kind == DOCUMENT:
        return _document_documents(session, scope.id)
    if scope.kind == DOSSIER:
        return _dossier_documents(session, scope.id)
    if scope.kind == TOPIC:
        return _topic_documents(session, scope.id, index)
    raise ScopeError(f"unknown scope: {scope.kind!r}")
