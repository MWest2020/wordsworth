# SPDX-License-Identifier: MIT
"""The table map (design.md "The table map"): `known_documents` first (two
foreign keys point at it), then `key_vault`, `pii_mappings`, `document_keys`
and `document_pseudonyms` -> `document_tokens`. Every copy streams its
source table in batches (`yield_per`), never loading a whole table; each
row is inserted only once (idempotent under a retried `rehearse`)."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import pseudonym_registry
from .keys import DEFAULT_DOMAIN
from .models import (AuditRecord, Document, DocumentPseudonym,
                     KeyVaultRecord, PiiMapping)
from .document_keys import DocumentKeyRecord
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord

_BATCH_SIZE = 500

#: wordsworth's `DocumentPseudonym.source` -> the service's `DocumentToken`
#: source (design.md "The table map"). Any other value aborts the copy.
SOURCE_MAP = {
    pseudonym_registry.MINTED: "copied_minted",
    pseudonym_registry.BACKFILLED: "copied_backfilled",
}


class UnknownPseudonymSource(Exception):
    """A `document_pseudonyms` row's `source` is neither `minted` nor
    `backfilled`; the table map has no rule for it, so the copy aborts
    rather than guess (design.md "The table map")."""


def _register_facts(session: Session, ids: list[UUID]) -> dict[UUID, tuple[str, datetime]]:
    """`(domain, registered_at)` per document, from each one's earliest
    `step == "register"` audit record -- the legacy case (no `domain` key
    in the payload) falls back to the default domain, as `pipeline.
    document_domain` does."""
    facts: dict[UUID, tuple[str, datetime]] = {}
    rows = session.execute(
        select(AuditRecord.document_id, AuditRecord.payload, AuditRecord.ts)
        .where(AuditRecord.document_id.in_(ids), AuditRecord.step == "register")
        .order_by(AuditRecord.document_id, AuditRecord.seq)
    )
    for document_id, payload, ts in rows:
        if document_id not in facts:
            facts[document_id] = (payload.get("domain") or DEFAULT_DOMAIN, ts)
    return facts


def _deleted_at(session: Session, ids: list[UUID]) -> dict[UUID, datetime]:
    """The `ts` of each document's latest transition to `deleted`, if any."""
    deleted: dict[UUID, datetime] = {}
    rows = session.execute(
        select(AuditRecord.document_id, AuditRecord.ts)
        .where(AuditRecord.document_id.in_(ids), AuditRecord.to_state == "deleted")
        .order_by(AuditRecord.document_id, AuditRecord.seq.desc())
    )
    for document_id, ts in rows:
        deleted.setdefault(document_id, ts)
    return deleted


def copy_known_documents(wordsworth: Session, service: Session,
                         *, batch_size: int = _BATCH_SIZE) -> int:
    count = 0
    result = wordsworth.execute(
        select(Document).execution_options(yield_per=batch_size)
    ).scalars()
    for chunk in result.partitions(batch_size):
        ids = [doc.id for doc in chunk]
        facts = _register_facts(wordsworth, ids)
        deleted = _deleted_at(wordsworth, ids)
        for doc in chunk:
            if service.get(KnownDocument, doc.id) is not None:
                continue
            domain, registered_at = facts[doc.id]
            service.add(KnownDocument(id=doc.id, domain=domain,
                                      registered_at=registered_at,
                                      deleted_at=deleted.get(doc.id)))
            count += 1
        service.flush()
    return count


def copy_key_vault(wordsworth: Session, service: Session,
                   *, batch_size: int = _BATCH_SIZE) -> int:
    count = 0
    result = wordsworth.execute(
        select(KeyVaultRecord).execution_options(yield_per=batch_size)
    ).scalars()
    for row in result:
        if service.get(ServiceKeyVaultRecord, row.key_id) is not None:
            continue
        service.add(ServiceKeyVaultRecord(
            key_id=row.key_id, scope=row.scope, wrapped_material=row.wrapped_material,
            status=row.status, created_at=row.created_at))
        count += 1
    service.flush()
    return count


def copy_pii_mappings(wordsworth: Session, service: Session,
                      *, batch_size: int = _BATCH_SIZE) -> int:
    count = 0
    result = wordsworth.execute(
        select(PiiMapping).execution_options(yield_per=batch_size)
    ).scalars()
    for row in result:
        if service.get(ServicePiiMapping, row.pseudonym) is not None:
            continue
        service.add(ServicePiiMapping(
            pseudonym=row.pseudonym, ciphertext=row.ciphertext, nonce=row.nonce,
            key_id=row.key_id, norm_version=row.norm_version, created_at=row.created_at))
        count += 1
    service.flush()
    return count


def copy_document_keys(wordsworth: Session, service: Session,
                       *, batch_size: int = _BATCH_SIZE) -> int:
    count = 0
    result = wordsworth.execute(
        select(DocumentKeyRecord).execution_options(yield_per=batch_size)
    ).scalars()
    for row in result:
        if service.get(ServiceDocumentKeyRecord, row.object_key) is not None:
            continue
        service.add(ServiceDocumentKeyRecord(
            object_key=row.object_key, document_id=row.document_id, key_id=row.key_id,
            kek_ref=row.kek_ref, wrapped_material=row.wrapped_material,
            created_at=row.created_at, sealed_at=row.sealed_at))
        count += 1
    service.flush()
    return count


def copy_document_tokens(wordsworth: Session, service: Session,
                         *, batch_size: int = _BATCH_SIZE) -> dict[str, int]:
    counts = {"copied_minted": 0, "copied_backfilled": 0}
    result = wordsworth.execute(
        select(DocumentPseudonym).execution_options(yield_per=batch_size)
    ).scalars()
    for row in result:
        try:
            source = SOURCE_MAP[row.source]
        except KeyError:
            raise UnknownPseudonymSource(row.source) from None
        if service.get(DocumentToken, (row.document_id, row.pseudonym)) is not None:
            continue
        service.add(DocumentToken(document_id=row.document_id, token=row.pseudonym,
                                  source=source, created_at=row.created_at))
        counts[source] += 1
    service.flush()
    return counts


def copy_all(wordsworth: Session, service: Session,
            *, batch_size: int = _BATCH_SIZE) -> dict[str, int]:
    """Copy every table of the map, `known_documents` first, and return the
    counts written per table (`document_tokens` split by its two sources)."""
    counts = {
        "known_documents": copy_known_documents(wordsworth, service, batch_size=batch_size),
        "key_vault": copy_key_vault(wordsworth, service, batch_size=batch_size),
        "pii_mappings": copy_pii_mappings(wordsworth, service, batch_size=batch_size),
        "document_keys": copy_document_keys(wordsworth, service, batch_size=batch_size),
    }
    token_counts = copy_document_tokens(wordsworth, service, batch_size=batch_size)
    counts["document_tokens_copied_minted"] = token_counts["copied_minted"]
    counts["document_tokens_copied_backfilled"] = token_counts["copied_backfilled"]
    return counts
