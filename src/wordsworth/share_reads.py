# SPDX-License-Identifier: MIT
"""Reading what a share did (console-share): the list of shares and one
share's page. ``shares.py`` (console-share-service) exports ``share`` and
``revoke`` only and is not touched here; this module only reads
``GrantRecord.share_id`` and never writes.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .grants import ACTIVE
from .models import GrantRecord
from .pii_categories import ppl_of_types

#: As many shares as a page shows, like ``console_list.CAP``.
LIST_CAP = 200


def _group(rows: list[GrantRecord]) -> dict:
    first = rows[0]
    expiries = [r.expires_at for r in rows if r.expires_at is not None]
    return {
        "share_id": first.share_id,
        "recipient": first.recipient,
        "actor": first.actor,
        "created_at": min(r.created_at for r in rows),
        "expires_at": max(expiries) if expiries else None,
        "ppl": None if first.role else ppl_of_types(first.allowed_types),
        "role": first.role,
        "document_ids": [str(r.document_id) for r in rows
                         if r.document_id is not None],
        "active": sum(1 for r in rows if r.status == ACTIVE),
        "revoked": sum(1 for r in rows if r.status != ACTIVE),
    }


def _by_share(session: Session) -> dict[str, list[GrantRecord]]:
    rows = session.execute(
        select(GrantRecord).where(GrantRecord.share_id.isnot(None))
        .order_by(GrantRecord.created_at.desc())
    ).scalars()
    by_id: dict[str, list[GrantRecord]] = {}
    order: list[str] = []
    for row in rows:
        if row.share_id not in by_id:
            by_id[row.share_id] = []
            order.append(row.share_id)
        by_id[row.share_id].append(row)
    return {sid: by_id[sid] for sid in order}


def listing(session: Session) -> tuple[list[dict], int]:
    """The most recently created ``LIST_CAP`` shares, newest first, and the
    total number of distinct share ids. Only the first ``LIST_CAP`` are
    grouped into a dict; the rest only count toward the total."""
    by_id = _by_share(session)
    capped = list(by_id.items())[:LIST_CAP]
    return [_group(rows) for _, rows in capped], len(by_id)


def get(session: Session, share_id: str) -> dict | None:
    """One share's rows, grouped -- or ``None`` for an id no grant carries."""
    rows = session.execute(
        select(GrantRecord).where(GrantRecord.share_id == share_id)
    ).scalars().all()
    if not rows:
        return None
    return _group(rows)
