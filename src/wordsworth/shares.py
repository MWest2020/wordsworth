# SPDX-License-Identifier: MIT
"""Sharing: one grant per live document, under one share id (console-share).

A share is a BATCH of ordinary grants issued through ``grants.issue_grant``
(the same function ``POST /grants`` uses), each with its own
``grant_issued`` event -- no widening of what that route allows. Every
refusal happens before the first grant is written. ``share`` never commits;
a failure partway through leaves nothing once the caller rolls back.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import console_data
from . import dossiers as dossiers_mod
from . import roles as roles_mod
from .audit import current_state
from .grants import ACTIVE, issue_grant, revoke_grant
from .models import Document, DossierDocument, GrantRecord, Topic
from .pii_categories import ppl_of_types, types_for_ppl
from .pipeline import document_domain

#: documents_in's own default, passed explicitly so a cut-off read is detectable.
TOPIC_LIMIT = 10000

#: `/console/shares` shows at most this many, like `console_list.CAP`.
LIST_CAP = 200


class ShareError(ValueError):
    """A share that cannot be issued or revoked."""


@dataclass
class Share:
    share_id: str
    recipient: str
    actor: str
    created_at: datetime
    expires_at: datetime
    ppl: int | None
    role: str | None
    document_ids: list[uuid.UUID] = field(default_factory=list)
    active: int = 0
    revoked: int = 0


def _from_rows(share_id: str, rows: list[GrantRecord]) -> Share:
    first = rows[0]
    active = sum(1 for r in rows if r.status == ACTIVE)
    return Share(share_id=share_id, recipient=first.recipient, actor=first.actor,
                created_at=first.created_at, expires_at=first.expires_at,
                ppl=None if first.role else ppl_of_types(first.allowed_types),
                role=first.role, document_ids=[r.document_id for r in rows],
                active=active, revoked=len(rows) - active)


def _validate(recipient: str, ppl: int | None, role: str | None,
             expires_at: datetime | None, session: Session) -> None:
    if not (recipient or "").strip():
        raise ShareError("a share needs a recipient")
    if (ppl is None) == (role is None):
        raise ShareError("name exactly one of a level (ppl) or a role")
    if ppl is not None and not (0 <= ppl <= 3):
        raise ShareError("ppl must be 0..3")
    if role is not None:
        if role == roles_mod.ADMIN:
            raise ShareError(f"role {roles_mod.ADMIN!r} cannot be shared at")
        row = roles_mod.by_name(session, role)
        if row is None:
            raise ShareError(f"unknown role {role!r}")
        if not row.active:
            raise ShareError(f"role {role!r} is switched off")
    if expires_at is None:
        raise ShareError("a share needs an expiry")
    if expires_at.tzinfo is None:
        raise ShareError("expires_at must be timezone-aware")
    if expires_at <= datetime.now(timezone.utc):
        raise ShareError("expires_at must be in the future")


def live_document_ids(session: Session, dossier_id: uuid.UUID) -> list[uuid.UUID]:
    """Every live member of a dossier, uncapped (not `console_list.documents`)."""
    states = console_data.latest_state_subquery()
    hidden = console_data.hidden_condition(states.c.to_state, Document.superseded_by)
    rows = (select(Document.id)
            .join(DossierDocument, DossierDocument.document_id == Document.id)
            .outerjoin(states, states.c.document_id == Document.id)
            .where(DossierDocument.dossier_id == dossier_id, ~hidden))
    return list(session.execute(rows).scalars())


def _scope_documents(session: Session, scope: tuple[str, str], index,
                     topic_limit: int) -> list[uuid.UUID]:
    kind, raw = scope
    if kind == "document":
        document_id = uuid.UUID(str(raw))  # malformed -> ValueError, same as ShareError's base
        doc = session.get(Document, document_id)
        if doc is None:
            raise ShareError(f"unknown document {raw!r}")
        hidden = console_data.is_hidden(current_state(session, document_id),
                                        doc.superseded_by)
        return [] if hidden else [document_id]
    if kind == "dossier":
        dossier = dossiers_mod.named(session, str(raw))
        if dossier is None:
            raise ShareError(f"unknown dossier {raw!r}")
        return live_document_ids(session, dossier.id)
    if kind == "topic":
        topic_id = uuid.UUID(str(raw))
        topic = session.get(Topic, topic_id)
        if topic is None:
            raise ShareError(f"unknown topic {raw!r}")
        live = set(live_document_ids(session, topic.dossier_id))
        docs = index.documents_in(str(topic.dossier_id), limit=topic_limit)
        if len(docs) == topic_limit:
            # Possibly cut off: a silent miss is worse than a refusal.
            raise ShareError("topic membership may be incomplete "
                             "(the index read hit its limit); nothing shared")
        members = {uuid.UUID(d.document_id) for d in docs
                  if str(topic_id) in d.topics}
        return sorted(members & live, key=str)
    raise ShareError(f"unknown scope kind {kind!r}")


def share(session: Session, store, key_audit, scope: tuple[str, str],
         recipient: str, *, ppl: int | None = None, role: str | None = None,
         expires_at: datetime, actor: str, index=None,
         topic_limit: int = TOPIC_LIMIT) -> Share:
    recipient = recipient.strip()
    _validate(recipient, ppl, role, expires_at, session)
    document_ids = _scope_documents(session, scope, index, topic_limit)
    if not document_ids:
        raise ShareError("this scope holds no live document; nothing to share")
    types = sorted(types_for_ppl(ppl)) if ppl is not None else []
    share_id = uuid.uuid4().hex
    for document_id in document_ids:
        domain = document_domain(session, document_id)
        grant = issue_grant(store, key_audit, recipient=recipient,
                            allowed_types=types, actor=actor,
                            document_id=document_id, expires_at=expires_at,
                            domain=domain, role=role)
        row = session.get(GrantRecord, grant.grant_id)
        if row is None:  # not a PostgresGrantStore -- cannot be revoked as one
            raise RuntimeError("shares.share needs a GrantRecord-backed store")
        row.share_id = share_id
    session.flush()
    return Share(share_id=share_id, recipient=recipient, actor=actor,
                created_at=datetime.now(timezone.utc), expires_at=expires_at,
                ppl=ppl, role=role, document_ids=document_ids,
                active=len(document_ids), revoked=0)


def revoke(session: Session, store, key_audit, share_id: str, actor: str) -> int:
    """Revoke every active grant of ``share_id``; 0 if already fully revoked."""
    active_rows = list(session.execute(
        select(GrantRecord)
        .where(GrantRecord.share_id == share_id, GrantRecord.status == ACTIVE)
        .with_for_update()).scalars())
    if not active_rows:
        exists = session.execute(
            select(GrantRecord.grant_id)
            .where(GrantRecord.share_id == share_id).limit(1)).first()
        if exists is None:
            raise ShareError(f"unknown share {share_id!r}")
        return 0
    for row in active_rows:
        revoke_grant(store, key_audit, row.grant_id, actor)
    return len(active_rows)


def get(session: Session, share_id: str) -> Share | None:
    """One share, active and revoked grants together."""
    rows = list(session.execute(
        select(GrantRecord).where(GrantRecord.share_id == share_id)
        .order_by(GrantRecord.created_at)).scalars())
    return _from_rows(share_id, rows) if rows else None


def listing(session: Session) -> tuple[list[Share], int]:
    """Every share, newest first, capped at `LIST_CAP`, and the true total."""
    rows = session.execute(
        select(GrantRecord).where(GrantRecord.share_id.isnot(None))).scalars()
    by_share: dict[str, list[GrantRecord]] = {}
    for row in rows:
        by_share.setdefault(row.share_id, []).append(row)
    ordered = sorted(by_share.items(), key=lambda kv: kv[1][0].created_at,
                     reverse=True)
    out = [_from_rows(share_id, grants) for share_id, grants in ordered[:LIST_CAP]]
    return out, len(ordered)
