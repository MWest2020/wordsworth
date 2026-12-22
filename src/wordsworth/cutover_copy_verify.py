# SPDX-License-Identifier: MIT
"""The six checks (design.md "The checks"): each a count of rows checked and
rows that failed, never a row's value, token or key. Keys are looked up by
``key_id`` only (``DurableKeyProvider.key``) -- nothing here calls
``current_key``, so a verification never mints."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import originals_envelope, pseudonym_registry
from .audit import current_state
from .crypto import decrypt
from .document_keys import DocumentKeyRecord as WordsworthDocumentKeyRecord
from .document_keys import DocumentKeys as WordsworthDocumentKeys
from .keys import DurableKeyProvider
from .keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import DocumentToken, KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import KnownDocument, PiiMapping as ServicePiiMapping
from .models import Document, DocumentPseudonym, KeyVaultRecord, PiiMapping
from .object_store import ObjectStore
from .pipeline import document_domain, get_anonymized_text
from .states import State

CHECK_NAMES = ("counts", "vault", "mappings", "originals", "domains", "registry")


@dataclass
class CheckResult:
    checked: int = 0
    failed: int = 0


@dataclass
class CopyReport:
    checks: dict[str, CheckResult] = field(
        default_factory=lambda: {name: CheckResult() for name in CHECK_NAMES})
    unsealed_key_rows: int = 0

    @property
    def failed_checks(self) -> list[str]:
        return [name for name in CHECK_NAMES if self.checks[name].failed]

    @property
    def ok(self) -> bool:
        return not self.failed_checks

    def as_dict(self) -> dict:
        return {"checks": {name: {"checked": r.checked, "failed": r.failed}
                           for name, r in self.checks.items()},
               "failed_checks": self.failed_checks,
               "unsealed_key_rows": self.unsealed_key_rows}


def _count(session: Session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _count_by_source(session: Session, model, column, value: str) -> int:
    return session.execute(
        select(func.count()).select_from(model).where(column == value)).scalar_one()


def check_counts(wordsworth: Session, service: Session, report: CopyReport) -> None:
    """Rows per table on both sides equal; ``document_tokens`` per source
    equals ``document_pseudonyms`` per source."""
    result = report.checks["counts"]
    pairs = [
        (_count(wordsworth, Document), _count(service, KnownDocument)),
        (_count(wordsworth, KeyVaultRecord), _count(service, ServiceKeyVaultRecord)),
        (_count(wordsworth, PiiMapping), _count(service, ServicePiiMapping)),
        (_count(wordsworth, WordsworthDocumentKeyRecord), _count(service, ServiceDocumentKeyRecord)),
        (_count(wordsworth, DocumentPseudonym), _count(service, DocumentToken)),
    ]
    for source, token_source in (("minted", "copied_minted"), ("backfilled", "copied_backfilled")):
        pairs.append((
            _count_by_source(wordsworth, DocumentPseudonym, DocumentPseudonym.source, source),
            _count_by_source(service, DocumentToken, DocumentToken.source, token_source)))
    result.checked = len(pairs)
    result.failed = sum(1 for ww, svc in pairs if ww != svc)


def check_vault(wordsworth: Session, service: Session, report: CopyReport) -> None:
    """Every ``key_vault`` row: same ``key_id``, ``scope``, ``status`` and
    byte-equal ``wrapped_material`` on both sides."""
    result = report.checks["vault"]
    rows = wordsworth.execute(select(KeyVaultRecord)).scalars().all()
    result.checked = len(rows)
    for row in rows:
        other = service.get(ServiceKeyVaultRecord, row.key_id)
        if other is None or (other.scope, other.status, other.wrapped_material) != (
                row.scope, row.status, row.wrapped_material):
            result.failed += 1


def check_mappings(wordsworth: Session, service: Session, *,
                   wordsworth_keys: DurableKeyProvider,
                   service_keys: DurableKeyProvider, report: CopyReport) -> None:
    """Every ``pii_mappings`` row decrypts to the same value with
    wordsworth's key and with the service's key for the same ``key_id``. A
    ``key_id`` missing on either side, or an unwrap that fails, is a failed
    row."""
    result = report.checks["mappings"]
    rows = wordsworth.execute(select(PiiMapping)).scalars().all()
    result.checked = len(rows)
    for row in rows:
        try:
            ww_plain = decrypt(wordsworth_keys.key(row.key_id).material,
                               row.ciphertext, row.nonce)
            svc_plain = decrypt(service_keys.key(row.key_id).material,
                                row.ciphertext, row.nonce)
            if ww_plain != svc_plain:
                result.failed += 1
        except Exception:
            result.failed += 1


def check_originals(wordsworth: Session, service: Session, *, objects: ObjectStore,
                    wordsworth_originals: WordsworthDocumentKeys,
                    service_originals: ServiceDocumentKeys, report: CopyReport) -> None:
    """Every sealed ``document_keys`` row: the sealed bytes, read once, open
    to the same SHA-256 digest through wordsworth's key path and the
    service's. Unsealed rows are counted (``unsealed_key_rows``), not
    opened."""
    result = report.checks["originals"]
    rows = wordsworth.execute(select(WordsworthDocumentKeyRecord)).scalars().all()
    sealed_rows = [row for row in rows if row.sealed_at is not None]
    report.unsealed_key_rows = len(rows) - len(sealed_rows)
    result.checked = len(sealed_rows)
    for row in sealed_rows:
        try:
            sealed = objects.get_raw(row.object_key)
            ww_key = wordsworth_originals.unwrap(wordsworth, row.object_key)
            svc_key = service_originals.unwrap(service, row.object_key)
            ww_plain = originals_envelope.open(ww_key.material, ww_key.key_id,
                                               row.object_key, sealed)
            svc_plain = originals_envelope.open(svc_key.material, svc_key.key_id,
                                                row.object_key, sealed)
            if hashlib.sha256(ww_plain).digest() != hashlib.sha256(svc_plain).digest():
                result.failed += 1
        except Exception:
            result.failed += 1


def check_domains(wordsworth: Session, service: Session, report: CopyReport) -> None:
    """Every ``known_documents.domain`` equals ``pipeline.document_domain``
    for that id; every deleted document has a ``deleted_at``, every live
    one has none."""
    result = report.checks["domains"]
    rows = service.execute(select(KnownDocument)).scalars().all()
    result.checked = len(rows)
    for row in rows:
        domain_ok = document_domain(wordsworth, row.id) == row.domain
        is_deleted = current_state(wordsworth, row.id) == State.DELETED
        tombstone_ok = is_deleted == (row.deleted_at is not None)
        if not (domain_ok and tombstone_ok):
            result.failed += 1


def check_registry(wordsworth: Session, service: Session, report: CopyReport) -> None:
    """Every live document: the tokens in its anonymized text
    (``pseudonym_registry.tokens_in``) are a subset of its copied
    ``document_tokens``."""
    result = report.checks["registry"]
    live_rows = service.execute(
        select(KnownDocument).where(KnownDocument.deleted_at.is_(None))).scalars().all()
    result.checked = len(live_rows)
    for row in live_rows:
        wanted = pseudonym_registry.tokens_in(get_anonymized_text(wordsworth, row.id) or "")
        have = set(service.execute(
            select(DocumentToken.token).where(DocumentToken.document_id == row.id)).scalars())
        if not wanted <= have:
            result.failed += 1


def verify_all(wordsworth: Session, service: Session, *, objects: ObjectStore,
               wordsworth_keys: DurableKeyProvider, service_keys: DurableKeyProvider,
               wordsworth_originals: WordsworthDocumentKeys,
               service_originals: ServiceDocumentKeys) -> CopyReport:
    report = CopyReport()
    check_counts(wordsworth, service, report)
    check_vault(wordsworth, service, report)
    check_mappings(wordsworth, service, wordsworth_keys=wordsworth_keys,
                   service_keys=service_keys, report=report)
    check_originals(wordsworth, service, objects=objects,
                    wordsworth_originals=wordsworth_originals,
                    service_originals=service_originals, report=report)
    check_domains(wordsworth, service, report)
    check_registry(wordsworth, service, report)
    return report
