# SPDX-License-Identifier: MIT
"""The table map (design.md "The table map"): wordsworth's key state, copied
into the service's database, in batches (`yield_per`) so a large table is
never loaded whole. `known_documents` first -- `document_keys` and
`document_tokens` hold a real foreign key to it."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .document_keys import DocumentKeyRecord
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import AuditRecord, Document, DocumentPseudonym, KeyVaultRecord, PiiMapping
from .pipeline import document_domain
from .pseudonym_registry import BACKFILLED, MINTED
from .states import State

_BATCH = 500

#: wordsworth's `document_pseudonyms.source` -> the service's `document_tokens.source`.
_SOURCE_MAP = {MINTED: "copied_minted", BACKFILLED: "copied_backfilled"}


class UnknownPseudonymSource(Exception):
    """A `document_pseudonyms` row's `source` is neither `minted` nor
    `backfilled` (design.md "The table map": "any other source aborts")."""


def _registered_at(session: Session, document_id) -> object:
    return session.execute(
        select(AuditRecord.ts)
        .where(AuditRecord.document_id == document_id, AuditRecord.step == "register")
        .order_by(AuditRecord.seq)
        .limit(1)
    ).scalar_one()


def _deleted_at(session: Session, document_id) -> object:
    return session.execute(
        select(AuditRecord.ts)
        .where(AuditRecord.document_id == document_id,
              AuditRecord.to_state == State.DELETED.value)
        .order_by(AuditRecord.seq.desc())
        .limit(1)
    ).scalar_one_or_none()


def _copy_known_documents(wsession: Session, ssession: Session) -> int:
    count = 0
    for document_id in wsession.execute(select(Document.id)).yield_per(_BATCH).scalars():
        ssession.add(KnownDocument(
            id=document_id, domain=document_domain(wsession, document_id),
            registered_at=_registered_at(wsession, document_id),
            deleted_at=_deleted_at(wsession, document_id)))
        count += 1
        if count % _BATCH == 0:
            ssession.flush()
    ssession.flush()
    return count


def _copy_key_vault(wsession: Session, ssession: Session) -> int:
    count = 0
    rows = wsession.execute(select(KeyVaultRecord)).yield_per(_BATCH).scalars()
    for row in rows:
        ssession.add(ServiceKeyVaultRecord(
            key_id=row.key_id, scope=row.scope, wrapped_material=row.wrapped_material,
            status=row.status, created_at=row.created_at))
        count += 1
        if count % _BATCH == 0:
            ssession.flush()
    ssession.flush()
    return count


def _copy_pii_mappings(wsession: Session, ssession: Session) -> int:
    count = 0
    rows = wsession.execute(select(PiiMapping)).yield_per(_BATCH).scalars()
    for row in rows:
        ssession.add(ServicePiiMapping(
            pseudonym=row.pseudonym, ciphertext=row.ciphertext, nonce=row.nonce,
            key_id=row.key_id, norm_version=row.norm_version, created_at=row.created_at))
        count += 1
        if count % _BATCH == 0:
            ssession.flush()
    ssession.flush()
    return count


def _copy_document_keys(wsession: Session, ssession: Session) -> int:
    count = 0
    rows = wsession.execute(select(DocumentKeyRecord)).yield_per(_BATCH).scalars()
    for row in rows:
        ssession.add(ServiceDocumentKeyRecord(
            object_key=row.object_key, document_id=row.document_id, key_id=row.key_id,
            kek_ref=row.kek_ref, wrapped_material=row.wrapped_material,
            created_at=row.created_at, sealed_at=row.sealed_at))
        count += 1
        if count % _BATCH == 0:
            ssession.flush()
    ssession.flush()
    return count


def _copy_document_tokens(wsession: Session, ssession: Session) -> int:
    count = 0
    rows = wsession.execute(select(DocumentPseudonym)).yield_per(_BATCH).scalars()
    for row in rows:
        source = _SOURCE_MAP.get(row.source)
        if source is None:
            raise UnknownPseudonymSource(
                f"document_pseudonyms row for {row.document_id} has source {row.source!r}")
        ssession.add(DocumentToken(
            document_id=row.document_id, token=row.pseudonym, source=source,
            created_at=row.created_at))
        count += 1
        if count % _BATCH == 0:
            ssession.flush()
    ssession.flush()
    return count


def copy_all(wsession: Session, ssession: Session) -> dict[str, int]:
    """Copy every table in design.md's map, `known_documents` first, and
    return the row count copied per service table."""
    return {
        "known_documents": _copy_known_documents(wsession, ssession),
        "key_vault": _copy_key_vault(wsession, ssession),
        "pii_mappings": _copy_pii_mappings(wsession, ssession),
        "document_keys": _copy_document_keys(wsession, ssession),
        "document_tokens": _copy_document_tokens(wsession, ssession),
    }
