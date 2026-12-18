# SPDX-License-Identifier: MIT
"""The six checks (design.md "The checks"): each a count of rows checked and
of rows that failed, never a value, a token or a key. Every check reads each
side's own copy of a row independently, by the same key, so an injected
mismatch in one table never also trips another check."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import originals_envelope
from . import pseudonym_registry
from .audit import current_state
from .crypto import decrypt
from .cutover_copy_keys import KeyPaths
from .document_keys import DocumentKeyRecord
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import Document, DocumentPseudonym, DocumentText, KeyVaultRecord, PiiMapping
from .object_store import ObjectStore
from .pipeline import document_domain
from .pseudonym_registry import BACKFILLED, MINTED
from .states import State

_BATCH = 500


@dataclass
class CheckResult:
    name: str
    checked: int
    failed: int


@dataclass
class CopyReport:
    checks: list[CheckResult] = field(default_factory=list)
    unsealed_key_rows: int = 0

    @property
    def ok(self) -> bool:
        return all(c.failed == 0 for c in self.checks)

    @property
    def failed_checks(self) -> list[str]:
        return [c.name for c in self.checks if c.failed > 0]


def _count(session: Session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


def _count_where(session: Session, model, *where) -> int:
    return session.execute(select(func.count()).select_from(model).where(*where)).scalar_one()


def _check_counts(wsession: Session, ssession: Session) -> CheckResult:
    pairs = [
        (_count(wsession, Document), _count(ssession, KnownDocument)),
        (_count(wsession, KeyVaultRecord), _count(ssession, ServiceKeyVaultRecord)),
        (_count(wsession, PiiMapping), _count(ssession, ServicePiiMapping)),
        (_count(wsession, DocumentKeyRecord), _count(ssession, ServiceDocumentKeyRecord)),
        (_count(wsession, DocumentPseudonym), _count(ssession, DocumentToken)),
    ]
    checked = failed = 0
    for want, got in pairs:
        checked += 1
        failed += int(want != got)
    for source, copied in ((MINTED, "copied_minted"), (BACKFILLED, "copied_backfilled")):
        checked += 1
        want = _count_where(wsession, DocumentPseudonym, DocumentPseudonym.source == source)
        got = _count_where(ssession, DocumentToken, DocumentToken.source == copied)
        failed += int(want != got)
    return CheckResult("counts", checked, failed)


def _check_vault(wsession: Session, ssession: Session) -> CheckResult:
    checked = failed = 0
    for row in wsession.execute(select(KeyVaultRecord)).yield_per(_BATCH).scalars():
        checked += 1
        s_row = ssession.get(ServiceKeyVaultRecord, row.key_id)
        if (s_row is None or s_row.scope != row.scope or s_row.status != row.status
                or s_row.wrapped_material != row.wrapped_material):
            failed += 1
    return CheckResult("vault", checked, failed)


def _check_mappings_decrypt(wsession: Session, ssession: Session, key_paths: KeyPaths) -> CheckResult:
    w_keys = key_paths.wordsworth_mapping_keys(wsession)
    s_keys = key_paths.service_mapping_keys(ssession)
    checked = failed = 0
    for pseudonym in wsession.execute(select(PiiMapping.pseudonym)).yield_per(_BATCH).scalars():
        checked += 1
        try:
            w_row = wsession.get(PiiMapping, pseudonym)
            s_row = ssession.get(ServicePiiMapping, pseudonym)
            if s_row is None:
                failed += 1
                continue
            w_plain = decrypt(w_keys.key(w_row.key_id).material, w_row.ciphertext, w_row.nonce)
            s_plain = decrypt(s_keys.key(s_row.key_id).material, s_row.ciphertext, s_row.nonce)
            if w_plain != s_plain:
                failed += 1
        except Exception:
            failed += 1
    return CheckResult("mappings_decrypt", checked, failed)


def _check_originals_open(wsession: Session, ssession: Session, key_paths: KeyPaths,
                          objects: ObjectStore) -> tuple[CheckResult, int]:
    w_keys = key_paths.wordsworth_originals_keys()
    s_keys = key_paths.service_originals_keys()
    checked = failed = unsealed = 0
    rows = wsession.execute(select(DocumentKeyRecord)).yield_per(_BATCH).scalars()
    for row in rows:
        if row.sealed_at is None:
            unsealed += 1
            continue
        checked += 1
        try:
            sealed = objects.get_raw(row.object_key)
            w_key = w_keys.unwrap(wsession, row.object_key)
            s_key = s_keys.unwrap(ssession, row.object_key)
            w_plain = originals_envelope.open(w_key.material, w_key.key_id, row.object_key, sealed)
            s_plain = originals_envelope.open(s_key.material, s_key.key_id, row.object_key, sealed)
            if hashlib.sha256(w_plain).digest() != hashlib.sha256(s_plain).digest():
                failed += 1
        except Exception:
            failed += 1
    return CheckResult("originals_open", checked, failed), unsealed


def _check_domains(wsession: Session, ssession: Session) -> CheckResult:
    checked = failed = 0
    for row in ssession.execute(select(KnownDocument)).yield_per(_BATCH).scalars():
        checked += 1
        is_deleted = current_state(wsession, row.id) == State.DELETED
        if row.domain != document_domain(wsession, row.id):
            failed += 1
        elif is_deleted != (row.deleted_at is not None):
            failed += 1
    return CheckResult("domains", checked, failed)


def _check_registry_complete(wsession: Session, ssession: Session) -> CheckResult:
    checked = failed = 0
    live_ids = ssession.execute(
        select(KnownDocument.id).where(KnownDocument.deleted_at.is_(None))
    ).scalars().all()
    for document_id in live_ids:
        text = wsession.execute(
            select(DocumentText.anonymized_text).where(DocumentText.document_id == document_id)
        ).scalar_one_or_none()
        if text is None:
            continue
        checked += 1
        wanted = pseudonym_registry.tokens_in(text)
        have = set(ssession.execute(
            select(DocumentToken.token).where(DocumentToken.document_id == document_id)
        ).scalars())
        if not wanted <= have:
            failed += 1
    return CheckResult("registry_complete", checked, failed)


def verify(wsession: Session, ssession: Session, key_paths: KeyPaths,
          objects: ObjectStore) -> CopyReport:
    """Run all six checks and return a `CopyReport`. Read-only on both
    sides: the caller decides whether to commit or roll back."""
    originals_check, unsealed = _check_originals_open(wsession, ssession, key_paths, objects)
    checks = [
        _check_counts(wsession, ssession),
        _check_vault(wsession, ssession),
        _check_mappings_decrypt(wsession, ssession, key_paths),
        originals_check,
        _check_domains(wsession, ssession),
        _check_registry_complete(wsession, ssession),
    ]
    return CopyReport(checks=checks, unsealed_key_rows=unsealed)
