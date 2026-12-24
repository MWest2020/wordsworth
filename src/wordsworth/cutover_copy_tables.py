# SPDX-License-Identifier: MIT
"""The table map (design.md "The table map"): copies rows from wordsworth's
session into the service's, in batches (``yield_per``), never loading a
whole table into memory. ``known_documents`` first -- both ``document_keys``
and ``document_tokens`` carry a foreign key to it."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .document_keys import DocumentKeyRecord as WordsworthDocumentKeyRecord
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import DocumentToken, KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import KnownDocument, PiiMapping as ServicePiiMapping
from .models import AuditRecord, Document, DocumentPseudonym, KeyVaultRecord, PiiMapping
from .pipeline import DEFAULT_DOMAIN
from .states import State

_BATCH = 500

#: document_pseudonyms.source -> document_tokens.source (design.md "The table map")
_SOURCE_MAP = {"minted": "copied_minted", "backfilled": "copied_backfilled"}


class UnknownPseudonymSource(Exception):
    """A ``document_pseudonyms.source`` this change does not know how to
    label in ``document_tokens`` -- design.md only maps ``minted`` and
    ``backfilled``; any other value aborts the copy."""


@dataclass
class CopyCounts:
    known_documents: int = 0
    key_vault: int = 0
    pii_mappings: int = 0
    document_keys: int = 0
    document_tokens: int = 0
    by_source: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"known_documents": self.known_documents, "key_vault": self.key_vault,
                "pii_mappings": self.pii_mappings, "document_keys": self.document_keys,
                "document_tokens": self.document_tokens, "by_source": dict(self.by_source)}


def _register_info(session: Session) -> dict:
    """``document_id`` -> ``(ts, domain)`` from each document's first
    ``register`` record, as ``pipeline.document_domain`` reads it; the
    default domain for a legacy record with none."""
    info: dict = {}
    for document_id, ts, payload in session.execute(
        select(AuditRecord.document_id, AuditRecord.ts, AuditRecord.payload)
        .where(AuditRecord.step == "register").order_by(AuditRecord.seq)
    ):
        info.setdefault(document_id,
                        (ts, (payload or {}).get("domain") or DEFAULT_DOMAIN))
    return info


def _deleted_info(session: Session) -> dict:
    """``document_id`` -> ``ts`` of its latest transition into ``deleted``
    (design.md; ordered by ``seq`` so a later one wins)."""
    return {document_id: ts for document_id, ts in session.execute(
        select(AuditRecord.document_id, AuditRecord.ts)
        .where(AuditRecord.to_state == State.DELETED.value)
        .order_by(AuditRecord.seq))}


def _flush_batch(session: Session, batch: list) -> None:
    if batch:
        session.add_all(batch)
        session.flush()
        batch.clear()


def copy_known_documents(wordsworth: Session, service: Session) -> int:
    registered = _register_info(wordsworth)
    deleted = _deleted_info(wordsworth)
    n = 0
    batch: list = []
    rows = wordsworth.execute(
        select(Document.id).execution_options(yield_per=_BATCH))
    for (document_id,) in rows:
        ts, domain = registered.get(document_id, (None, DEFAULT_DOMAIN))
        batch.append(KnownDocument(id=document_id, domain=domain,
                                   registered_at=ts, deleted_at=deleted.get(document_id)))
        n += 1
        if len(batch) >= _BATCH:
            _flush_batch(service, batch)
    _flush_batch(service, batch)
    return n


def copy_key_vault(wordsworth: Session, service: Session) -> int:
    n = 0
    batch: list = []
    rows = wordsworth.execute(
        select(KeyVaultRecord).execution_options(yield_per=_BATCH)).scalars()
    for row in rows:
        batch.append(ServiceKeyVaultRecord(
            key_id=row.key_id, scope=row.scope, wrapped_material=row.wrapped_material,
            status=row.status, created_at=row.created_at))
        n += 1
        if len(batch) >= _BATCH:
            _flush_batch(service, batch)
    _flush_batch(service, batch)
    return n


def copy_pii_mappings(wordsworth: Session, service: Session) -> int:
    n = 0
    batch: list = []
    rows = wordsworth.execute(
        select(PiiMapping).execution_options(yield_per=_BATCH)).scalars()
    for row in rows:
        batch.append(ServicePiiMapping(
            pseudonym=row.pseudonym, ciphertext=row.ciphertext, nonce=row.nonce,
            key_id=row.key_id, norm_version=row.norm_version, created_at=row.created_at))
        n += 1
        if len(batch) >= _BATCH:
            _flush_batch(service, batch)
    _flush_batch(service, batch)
    return n


def copy_document_keys(wordsworth: Session, service: Session) -> int:
    n = 0
    batch: list = []
    rows = wordsworth.execute(
        select(WordsworthDocumentKeyRecord).execution_options(yield_per=_BATCH)).scalars()
    for row in rows:
        batch.append(ServiceDocumentKeyRecord(
            object_key=row.object_key, document_id=row.document_id, key_id=row.key_id,
            kek_ref=row.kek_ref, wrapped_material=row.wrapped_material,
            created_at=row.created_at, sealed_at=row.sealed_at))
        n += 1
        if len(batch) >= _BATCH:
            _flush_batch(service, batch)
    _flush_batch(service, batch)
    return n


def copy_document_tokens(wordsworth: Session, service: Session) -> tuple[int, dict[str, int]]:
    n = 0
    by_source: dict[str, int] = {}
    batch: list = []
    rows = wordsworth.execute(
        select(DocumentPseudonym).execution_options(yield_per=_BATCH)).scalars()
    for row in rows:
        try:
            source = _SOURCE_MAP[row.source]
        except KeyError:
            raise UnknownPseudonymSource(row.source) from None
        batch.append(DocumentToken(document_id=row.document_id, token=row.pseudonym,
                                   source=source, created_at=row.created_at))
        n += 1
        by_source[source] = by_source.get(source, 0) + 1
        if len(batch) >= _BATCH:
            _flush_batch(service, batch)
    _flush_batch(service, batch)
    return n, by_source


def copy_all(wordsworth: Session, service: Session) -> CopyCounts:
    """Every table, in the order the foreign keys require. The caller owns
    both transactions -- nothing here commits."""
    counts = CopyCounts()
    counts.known_documents = copy_known_documents(wordsworth, service)
    counts.key_vault = copy_key_vault(wordsworth, service)
    counts.pii_mappings = copy_pii_mappings(wordsworth, service)
    counts.document_keys = copy_document_keys(wordsworth, service)
    counts.document_tokens, counts.by_source = copy_document_tokens(wordsworth, service)
    return counts
