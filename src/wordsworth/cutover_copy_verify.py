# SPDX-License-Identifier: MIT
"""The six checks (design.md "The checks"): each a count of rows checked and
of rows that failed. A failed check names itself, never a row's value, token
or key -- `CopyReport` carries no detail beyond those counts."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import originals_envelope
from .cutover_copy_keys import KeyPaths
from .cutover_copy_tables import SOURCE_MAP, deleted_at_of
from .crypto import decrypt
from .document_keys import DocumentKeyRecord as WsDocumentKeyRecord
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import Document, DocumentPseudonym, DocumentText
from .models import KeyVaultRecord as WsKeyVaultRecord
from .models import PiiMapping as WsPiiMapping
from .object_store import ObjectStore
from .pipeline import document_domain
from .pseudonym_registry import tokens_in


@dataclass(frozen=True)
class CheckResult:
    checked: int
    failed: int


@dataclass
class CopyReport:
    checks: dict[str, CheckResult] = field(default_factory=dict)
    failed_checks: list[str] = field(default_factory=list)
    unsealed_key_rows: int = 0

    @property
    def ok(self) -> bool:
        return not self.failed_checks


def check_counts(ws_session: Session, service_session: Session) -> tuple[int, int]:
    checked = failed = 0
    for ws_model, service_model in ((Document, KnownDocument),
                                     (WsKeyVaultRecord, ServiceKeyVaultRecord),
                                     (WsPiiMapping, ServicePiiMapping),
                                     (WsDocumentKeyRecord, ServiceDocumentKeyRecord)):
        checked += 1
        ws_count = ws_session.execute(select(func.count()).select_from(ws_model)).scalar_one()
        service_count = service_session.execute(
            select(func.count()).select_from(service_model)).scalar_one()
        if ws_count != service_count:
            failed += 1

    checked += 1
    by_source = dict(ws_session.execute(
        select(DocumentPseudonym.source, func.count()).group_by(DocumentPseudonym.source)).all())
    expected = {SOURCE_MAP.get(s, s): n for s, n in by_source.items()}
    actual = dict(service_session.execute(
        select(DocumentToken.source, func.count()).group_by(DocumentToken.source)).all())
    if expected != actual:
        failed += 1
    return checked, failed


def check_vault(ws_session: Session, service_session: Session) -> tuple[int, int]:
    checked = failed = 0
    for row in ws_session.execute(select(WsKeyVaultRecord)).scalars().yield_per(200):
        checked += 1
        other = service_session.get(ServiceKeyVaultRecord, row.key_id)
        if (other is None or other.scope != row.scope or other.status != row.status
                or other.wrapped_material != row.wrapped_material):
            failed += 1
    return checked, failed


def check_mappings(ws_session: Session, service_session: Session,
                   key_paths: KeyPaths) -> tuple[int, int]:
    checked = failed = 0
    ws_keys = key_paths.wordsworth_keys(ws_session)
    service_keys = key_paths.service_keys(service_session)
    for row in ws_session.execute(select(WsPiiMapping)).scalars().yield_per(200):
        checked += 1
        try:
            ws_plain = decrypt(ws_keys.key(row.key_id).material, row.ciphertext, row.nonce)
            other = service_session.get(ServicePiiMapping, row.pseudonym)
            if other is None:
                failed += 1
                continue
            service_plain = decrypt(service_keys.key(other.key_id).material,
                                    other.ciphertext, other.nonce)
            if ws_plain != service_plain:
                failed += 1
        except Exception:
            failed += 1
    return checked, failed


def check_originals(ws_session: Session, service_session: Session, key_paths: KeyPaths,
                    objects: ObjectStore) -> tuple[int, int, int]:
    checked = failed = unsealed = 0
    ws_doc_keys = key_paths.wordsworth_document_keys()
    service_doc_keys = key_paths.service_document_keys()
    for row in ws_session.execute(select(WsDocumentKeyRecord)).scalars().yield_per(200):
        if row.sealed_at is None:
            unsealed += 1
            continue
        checked += 1
        try:
            raw = objects.get_raw(row.object_key)
            ws_key = ws_doc_keys.unwrap(ws_session, row.object_key)
            ws_plain = originals_envelope.open(ws_key.material, ws_key.key_id,
                                               row.object_key, raw)
            service_key = service_doc_keys.unwrap(service_session, row.object_key)
            service_plain = originals_envelope.open(service_key.material, service_key.key_id,
                                                     row.object_key, raw)
            if hashlib.sha256(ws_plain).digest() != hashlib.sha256(service_plain).digest():
                failed += 1
        except Exception:
            failed += 1
    return checked, failed, unsealed


def check_domains(ws_session: Session, service_session: Session) -> tuple[int, int]:
    checked = failed = 0
    for row in service_session.execute(select(KnownDocument)).scalars().yield_per(200):
        checked += 1
        domain = document_domain(ws_session, row.id)
        deleted_at = deleted_at_of(ws_session, row.id)
        if row.domain != domain or (row.deleted_at is None) != (deleted_at is None):
            failed += 1
    return checked, failed


def check_registry(ws_session: Session, service_session: Session) -> tuple[int, int]:
    checked = failed = 0
    for (document_id,) in ws_session.execute(select(Document.id)):
        if deleted_at_of(ws_session, document_id) is not None:
            continue
        anonymized = ws_session.execute(
            select(DocumentText.anonymized_text)
            .where(DocumentText.document_id == document_id)).scalar_one_or_none()
        tokens = tokens_in(anonymized or "")
        if not tokens:
            continue
        checked += 1
        copied = set(service_session.execute(
            select(DocumentToken.token)
            .where(DocumentToken.document_id == document_id)).scalars())
        if not tokens <= copied:
            failed += 1
    return checked, failed


def verify(ws_session: Session, service_session: Session, key_paths: KeyPaths,
          objects: ObjectStore) -> CopyReport:
    checks: dict[str, CheckResult] = {}
    c, f = check_counts(ws_session, service_session)
    checks["counts"] = CheckResult(c, f)
    c, f = check_vault(ws_session, service_session)
    checks["vault"] = CheckResult(c, f)
    c, f = check_mappings(ws_session, service_session, key_paths)
    checks["mappings"] = CheckResult(c, f)
    c, f, unsealed = check_originals(ws_session, service_session, key_paths, objects)
    checks["originals"] = CheckResult(c, f)
    c, f = check_domains(ws_session, service_session)
    checks["domains"] = CheckResult(c, f)
    c, f = check_registry(ws_session, service_session)
    checks["registry"] = CheckResult(c, f)
    failed_checks = [name for name, r in checks.items() if r.failed]
    return CopyReport(checks=checks, failed_checks=failed_checks, unsealed_key_rows=unsealed)
