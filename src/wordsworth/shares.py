# SPDX-License-Identifier: MIT
"""Issuing and revoking a share: a batch of per-document grants under one
share id (console-share-service, split out of `console-share` #627).

A share never widens what `POST /grants` can already do -- it only narrows:
always a document scope, always an expiry, never the `beheerder` role, never
a role that is switched off. `share()` issues one ordinary grant per live
document through `grants.issue_grant`, all in the caller's transaction: the
grants, their events and the `share_id` commit together or not at all. The
caller owns the transaction; this module never commits.

No gate lives here. The function does not know who the caller is beyond
`actor` -- that decision belongs to the routes that call it (`console-share`).
Scope resolution (which documents a document/topic/dossier scope names) lives
in `share_scope.py`, kept separate to stay under 200 lines here.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import roles
from .grants import ACTIVE, GrantStore, issue_grant, revoke_grant
from .key_audit import KeyLifecycleAudit
from .models import GrantRecord
from .pii_categories import types_for_ppl
from .pipeline import document_domain
from .roles import ADMIN
from .search_index import SearchIndex
from .share_scope import DOCUMENT, DOSSIER, TOPIC, Scope, ScopeError
from .share_scope import resolve as resolve_scope

__all__ = ["DOCUMENT", "DOSSIER", "TOPIC", "Scope", "Share", "ShareError",
           "ShareNotFound", "share", "revoke"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ShareError(ValueError):
    """A share that cannot be issued or revoked."""


class ShareNotFound(ShareError):
    """An unknown share id. The console turns this into 404."""


@dataclass(frozen=True)
class Share:
    share_id: str
    grant_ids: list[str]


def _resolve_types(session: Session, ppl: int | None, role: str | None
                   ) -> tuple[list[str], str | None]:
    if (ppl is None) == (role is None):
        raise ShareError("name exactly one of ppl or role")
    if ppl is not None:
        if not 0 <= ppl <= 3:
            raise ShareError("ppl must be 0..3")
        return sorted(types_for_ppl(ppl)), None
    role_name = role.strip()
    if role_name == ADMIN:
        raise ShareError(f"role {role_name!r} may not be shared")
    role_row = roles.by_name(session, role_name)
    if role_row is None:
        raise ShareError(f"unknown role: {role_name}")
    if not role_row.active:
        raise ShareError(f"role {role_name!r} is switched off")
    return [], role_name


def _validate_expiry(expires_at: datetime | None) -> None:
    if expires_at is None:
        raise ShareError("a share needs an expiry")
    if expires_at.tzinfo is None:
        raise ShareError("expires_at must be timezone-aware")
    if expires_at <= _now():
        raise ShareError("expires_at must be in the future")


def share(session: Session, store: GrantStore, key_audit: KeyLifecycleAudit,
          scope: Scope, recipient: str, *, ppl: int | None = None,
          role: str | None = None, expires_at: datetime, actor: str,
          index: SearchIndex | None = None) -> Share:
    """Issue one grant per live document of `scope`, under one share id, in
    one transaction. Every refusal happens before the first write."""
    recipient = (recipient or "").strip()
    if not recipient:
        raise ShareError("a share needs a recipient")
    types, role_name = _resolve_types(session, ppl, role)
    _validate_expiry(expires_at)
    try:
        documents = resolve_scope(session, scope, index)
    except ScopeError as exc:
        raise ShareError(str(exc)) from exc

    share_id = uuid.uuid4().hex
    grant_ids = []
    for document_id in documents:
        grant = issue_grant(store, key_audit, recipient=recipient,
                            allowed_types=types, actor=actor,
                            document_id=document_id, expires_at=expires_at,
                            domain=document_domain(session, document_id),
                            role=role_name)
        row = session.get(GrantRecord, grant.grant_id)
        if row is None:
            raise ShareError("a share needs a durable grant store")
        row.share_id = share_id
        grant_ids.append(grant.grant_id)
    session.flush()
    return Share(share_id=share_id, grant_ids=grant_ids)


def _share_rows_query(share_id: str):
    return select(GrantRecord).where(GrantRecord.share_id == share_id).with_for_update()


def revoke(session: Session, store: GrantStore, key_audit: KeyLifecycleAudit,
          share_id: str, actor: str) -> int:
    """Revoke every active grant of `share_id`, one `grant_revoked` event
    each. Locks the share's grant rows before revoking any of them, so two
    revokes at once write one event per grant and never two."""
    rows = session.execute(_share_rows_query(share_id)).scalars().all()
    if not rows:
        raise ShareNotFound(f"unknown share: {share_id}")
    count = 0
    for row in rows:
        if row.status != ACTIVE:
            continue
        revoke_grant(store, key_audit, row.grant_id, actor=actor)
        count += 1
    return count
