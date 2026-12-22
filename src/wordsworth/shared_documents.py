# SPDX-License-Identifier: MIT
"""Whether a document is shared with a caller, and what is (``share-recipient-read``).

One query decides both the door (``is_shared``) and the list
(``listing``): a document the door refuses can never appear on "gedeeld met
mij", and the other way round.

Recipient match is decided by ``grants._is_recipient`` alone, in Python,
after the SQL filters have narrowed the candidates -- exact, whitespace
ignored, no case folding, no prefix. Rewriting that comparison in SQL would
make two versions of the same rule to keep in agreement; this reads every
live, active, document-scoped grant and filters in Python instead, which is
cheap at the scale this query runs at (a page a person opens).

``now`` is always an argument, never the database's own clock function or the
wall clock read here -- the boundary a test passes has to be the boundary
this module checks, not whatever moment the test happens to run.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import console_data
from .grants import ACTIVE, _is_recipient
from .models import Document, GrantRecord, Role


def _now() -> datetime:
    return datetime.now(timezone.utc)


def candidates(now: datetime):
    """The one ``SELECT`` over grants that could admit a reader by share
    alone: active, document-scoped, unexpired (or ``now`` one second before
    the boundary), naming no role or one that is active, on a document that
    is not hidden (deleted or superseded)."""
    states = console_data.latest_state_subquery()
    hidden = console_data.hidden_condition(states.c.to_state, Document.superseded_by)
    role_ok = GrantRecord.role.is_(None) | GrantRecord.role.in_(
        select(Role.name).where(Role.active.is_(True)))
    return (
        select(GrantRecord)
        .join(Document, Document.id == GrantRecord.document_id)
        .outerjoin(states, states.c.document_id == Document.id)
        .where(GrantRecord.status == ACTIVE,
               GrantRecord.document_id.isnot(None),
               (GrantRecord.expires_at.is_(None)) | (GrantRecord.expires_at > now),
               role_ok, ~hidden)
    )


def live_shares(session: Session, caller: str | None, now: datetime,
                document_id: UUID | None = None) -> list[GrantRecord]:
    """The live, document-scoped grants admitting ``caller`` -- any one of
    several on the same document counts. Narrowed to one document when
    ``document_id`` is given."""
    query = candidates(now)
    if document_id is not None:
        query = query.where(GrantRecord.document_id == document_id)
    rows = session.execute(query).scalars()
    return [row for row in rows if _is_recipient(caller, row.recipient)]


def is_shared(session: Session, caller: str | None, document_id: UUID,
             now: datetime) -> bool:
    """Whether ``caller`` may read ``document_id`` by share alone."""
    return bool(live_shares(session, caller, now, document_id))


def listing(session: Session, caller: str | None, now: datetime) -> list[dict]:
    """One row per document shared with ``caller`` -- never two rows for a
    document several grants cover, and never a document the door refuses."""
    by_document: dict[UUID, list[GrantRecord]] = {}
    for row in live_shares(session, caller, now):
        by_document.setdefault(row.document_id, []).append(row)
    out = []
    for document_id, rows in by_document.items():
        doc = session.get(Document, document_id)
        expires = [r.expires_at for r in rows]
        latest_expiry = None if any(e is None for e in expires) else max(expires)
        out.append({"document_id": str(document_id), "label": neutral_label(doc),
                    "expires_at": latest_expiry})
    return out


def neutral_label(doc) -> str:
    """"document <hash8>" -- never the filename, for a caller admitted by a
    share alone. A filename is not pseudonymised, and Woo filenames often
    hold names. The hash is the same first eight characters
    ``console_data.label`` already falls back to for a document without one."""
    key = (doc.object_key or "").split("/")[-1] if doc is not None else ""
    return f"document {key[:8]}" if key else "document"
