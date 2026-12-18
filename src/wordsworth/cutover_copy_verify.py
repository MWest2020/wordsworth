# SPDX-License-Identifier: MIT
"""The six checks (design.md "The checks"): each is a count of rows checked
and of rows that failed. A failed check names itself, never a row's value,
token or key -- `CopyReport` carries counts and failed-check names only.

Rejected: sampling (the one broken key is the one a sample misses);
comparing ciphertexts only (it would not prove the service can unwrap);
holding both plaintexts for an original (a digest per side is enough)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import originals_envelope, pseudonym_registry
from .audit import current_state
from .crypto import decrypt
from .cutover_copy_keys import Sides, service_key_provider, wordsworth_key_provider
from .cutover_copy_tables import SOURCE_MAP
from .document_keys import DocumentKeyRecord
from .models import Document, DocumentPseudonym, DocumentText, KeyVaultRecord, PiiMapping
from .pipeline import document_domain
from .states import State

from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping


@dataclass
class CheckResult:
    name: str
    checked: int = 0
    failed: int = 0


@dataclass
class CopyReport:
    checks: list[CheckResult] = field(default_factory=list)
    unsealed_key_rows: int = 0

    @property
    def failed_checks(self) -> list[str]:
        return [c.name for c in self.checks if c.failed]

    @property
    def ok(self) -> bool:
        return not self.failed_checks


def _count(session: Session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _check_counts(wordsworth: Session, service: Session) -> CheckResult:
    result = CheckResult("counts")
    pairs = (
        (Document, KnownDocument), (KeyVaultRecord, ServiceKeyVaultRecord),
        (PiiMapping, ServicePiiMapping), (DocumentKeyRecord, ServiceDocumentKeyRecord),
    )
    for ws_model, svc_model in pairs:
        result.checked += 1
        if _count(wordsworth, ws_model) != _count(service, svc_model):
            result.failed += 1
    for ws_source, svc_source in SOURCE_MAP.items():
        result.checked += 1
        ws_n = wordsworth.execute(
            select(func.count()).select_from(DocumentPseudonym)
            .where(DocumentPseudonym.source == ws_source)).scalar_one()
        svc_n = service.execute(
            select(func.count()).select_from(DocumentToken)
            .where(DocumentToken.source == svc_source)).scalar_one()
        if ws_n != svc_n:
            result.failed += 1
    return result


def _check_vault(wordsworth: Session, service: Session) -> CheckResult:
    result = CheckResult("vault")
    for row in wordsworth.execute(select(KeyVaultRecord)).scalars():
        result.checked += 1
        other = service.get(ServiceKeyVaultRecord, row.key_id)
        if (other is None or other.scope != row.scope or other.status != row.status
                or other.wrapped_material != row.wrapped_material):
            result.failed += 1
    return result


def _check_mappings(wordsworth: Session, service: Session, sides: Sides) -> CheckResult:
    result = CheckResult("mappings_decrypt")
    ws_keys = wordsworth_key_provider(sides, wordsworth)
    svc_keys = service_key_provider(sides, service)
    for row in wordsworth.execute(select(PiiMapping)).scalars():
        result.checked += 1
        try:
            ws_value = decrypt(ws_keys.key(row.key_id).material, row.ciphertext, row.nonce)
            svc_value = decrypt(svc_keys.key(row.key_id).material, row.ciphertext, row.nonce)
        except Exception:
            result.failed += 1
            continue
        if ws_value != svc_value:
            result.failed += 1
    return result


def _check_originals(wordsworth: Session, service: Session,
                     sides: Sides) -> tuple[CheckResult, int]:
    result = CheckResult("originals_open")
    unsealed = 0
    for row in wordsworth.execute(select(DocumentKeyRecord)).scalars():
        if row.sealed_at is None:
            unsealed += 1
            continue
        result.checked += 1
        try:
            sealed = sides.wordsworth_objects.get_raw(row.object_key)
            ws_key = sides.wordsworth_doc_keys.unwrap(wordsworth, row.object_key)
            svc_key = sides.service_doc_keys.unwrap(service, row.object_key)
            ws_plain = originals_envelope.open(ws_key.material, ws_key.key_id,
                                               row.object_key, sealed)
            svc_plain = originals_envelope.open(svc_key.material, svc_key.key_id,
                                                row.object_key, sealed)
        except Exception:
            result.failed += 1
            continue
        if hashlib.sha256(ws_plain).digest() != hashlib.sha256(svc_plain).digest():
            result.failed += 1
    return result, unsealed


def _check_domains(wordsworth: Session, service: Session) -> CheckResult:
    result = CheckResult("domains")
    for row in service.execute(select(KnownDocument)).scalars():
        result.checked += 1
        domain = document_domain(wordsworth, row.id)
        deleted = current_state(wordsworth, row.id) == State.DELETED
        if row.domain != domain:
            result.failed += 1
        elif deleted != (row.deleted_at is not None):
            result.failed += 1
    return result


def _check_registry(wordsworth: Session, service: Session) -> CheckResult:
    result = CheckResult("registry_complete")
    for row in wordsworth.execute(select(DocumentText)).scalars():
        if current_state(wordsworth, row.document_id) == State.DELETED:
            continue
        result.checked += 1
        tokens = pseudonym_registry.tokens_in(row.anonymized_text)
        copied = set(service.execute(
            select(DocumentToken.token)
            .where(DocumentToken.document_id == row.document_id)).scalars())
        if not tokens <= copied:
            result.failed += 1
    return result


def verify(wordsworth: Session, service: Session, sides: Sides) -> CopyReport:
    """The six checks, in order. Never mints a key and never loads a value,
    token or key into the report -- only counts and check names."""
    originals_check, unsealed = _check_originals(wordsworth, service, sides)
    return CopyReport(checks=[
        _check_counts(wordsworth, service),
        _check_vault(wordsworth, service),
        _check_mappings(wordsworth, service, sides),
        originals_check,
        _check_domains(wordsworth, service),
        _check_registry(wordsworth, service),
    ], unsealed_key_rows=unsealed)
