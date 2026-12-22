# SPDX-License-Identifier: MIT
"""The table map (design.md "The table map"): copying wordsworth's key state
into the key service's database, in batches (``yield_per``), never loading a
whole table. ``copy_all`` runs ``known_documents`` first -- ``document_keys``
and ``document_tokens`` both carry a foreign key to it."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .document_keys import DocumentKeyRecord as WsDocumentKeyRecord
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import AuditRecord, Document, DocumentPseudonym
from .models import KeyVaultRecord as WsKeyVaultRecord
from .models import PiiMapping as WsPiiMapping
from .pipeline import document_domain
from .pseudonym_registry import BACKFILLED, MINTED
from .states import State

BATCH = 500

#: design.md "The table map": any other ``document_pseudonyms.source`` aborts.
SOURCE_MAP = {MINTED: "copied_minted", BACKFILLED: "copied_backfilled"}

#: The five tables a copy writes, service-side -- shared by the
#: target-empty precondition and a ``verify``-mode report.
TABLES = [
    ("known_documents", KnownDocument),
    ("document_tokens", DocumentToken),
    ("key_vault", ServiceKeyVaultRecord),
    ("pii_mappings", ServicePiiMapping),
    ("document_keys", ServiceDocumentKeyRecord),
]


class UnknownPseudonymSource(Exception):
    """A ``document_pseudonyms`` row names a source the table map has no
    rule for (design.md: "any other source aborts")."""


def table_counts(service_session: Session) -> dict[str, int]:
    return {name: service_session.execute(
        select(func.count()).select_from(model)).scalar_one() for name, model in TABLES}


def register_ts_of(session: Session, document_id):
    """The ``register`` audit record's own ``ts`` (design.md: `registered_at`
    = the register record's `ts`) -- same filter as `pipeline.document_domain`."""
    return session.execute(
        select(AuditRecord.ts)
        .where(AuditRecord.document_id == document_id, AuditRecord.step == "register")
        .order_by(AuditRecord.seq).limit(1)
    ).scalar_one_or_none()


def deleted_at_of(session: Session, document_id):
    """``ts`` of the latest transition to ``deleted``, else ``None``."""
    return session.execute(
        select(AuditRecord.ts)
        .where(AuditRecord.document_id == document_id,
               AuditRecord.to_state == State.DELETED.value)
        .order_by(AuditRecord.seq.desc()).limit(1)
    ).scalar_one_or_none()


def copy_known_documents(ws_session: Session, service_session: Session, *,
                         batch_size: int = BATCH) -> int:
    count = 0
    for doc in ws_session.execute(select(Document)).scalars().yield_per(batch_size):
        service_session.add(KnownDocument(
            id=doc.id, domain=document_domain(ws_session, doc.id),
            registered_at=register_ts_of(ws_session, doc.id),
            deleted_at=deleted_at_of(ws_session, doc.id)))
        count += 1
        if count % batch_size == 0:
            service_session.flush()
    service_session.flush()
    return count


def copy_key_vault(ws_session: Session, service_session: Session, *,
                   batch_size: int = BATCH) -> int:
    count = 0
    for row in ws_session.execute(select(WsKeyVaultRecord)).scalars().yield_per(batch_size):
        service_session.add(ServiceKeyVaultRecord(
            key_id=row.key_id, scope=row.scope, wrapped_material=row.wrapped_material,
            status=row.status, created_at=row.created_at))
        count += 1
        if count % batch_size == 0:
            service_session.flush()
    service_session.flush()
    return count


def copy_pii_mappings(ws_session: Session, service_session: Session, *,
                      batch_size: int = BATCH) -> int:
    count = 0
    for row in ws_session.execute(select(WsPiiMapping)).scalars().yield_per(batch_size):
        service_session.add(ServicePiiMapping(
            pseudonym=row.pseudonym, ciphertext=row.ciphertext, nonce=row.nonce,
            key_id=row.key_id, norm_version=row.norm_version, created_at=row.created_at))
        count += 1
        if count % batch_size == 0:
            service_session.flush()
    service_session.flush()
    return count


def copy_document_keys(ws_session: Session, service_session: Session, *,
                       batch_size: int = BATCH) -> int:
    count = 0
    for row in ws_session.execute(select(WsDocumentKeyRecord)).scalars().yield_per(batch_size):
        service_session.add(ServiceDocumentKeyRecord(
            object_key=row.object_key, document_id=row.document_id, key_id=row.key_id,
            kek_ref=row.kek_ref, wrapped_material=row.wrapped_material,
            created_at=row.created_at, sealed_at=row.sealed_at))
        count += 1
        if count % batch_size == 0:
            service_session.flush()
    service_session.flush()
    return count


def copy_document_tokens(ws_session: Session, service_session: Session, *,
                         batch_size: int = BATCH) -> dict[str, int]:
    counts: dict[str, int] = {}
    count = 0
    for row in ws_session.execute(select(DocumentPseudonym)).scalars().yield_per(batch_size):
        try:
            source = SOURCE_MAP[row.source]
        except KeyError:
            raise UnknownPseudonymSource(
                f"document_pseudonyms.source {row.source!r} has no table-map rule") from None
        service_session.add(DocumentToken(
            document_id=row.document_id, token=row.pseudonym, source=source,
            created_at=row.created_at))
        counts[source] = counts.get(source, 0) + 1
        count += 1
        if count % batch_size == 0:
            service_session.flush()
    service_session.flush()
    return counts


def copy_all(ws_session: Session, service_session: Session) -> dict:
    """Every table, ``known_documents`` first. Returns the counts copied,
    the report's ``tables`` field."""
    return {
        "known_documents": copy_known_documents(ws_session, service_session),
        "key_vault": copy_key_vault(ws_session, service_session),
        "pii_mappings": copy_pii_mappings(ws_session, service_session),
        "document_keys": copy_document_keys(ws_session, service_session),
        "document_tokens": copy_document_tokens(ws_session, service_session),
    }
