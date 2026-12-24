# SPDX-License-Identifier: MIT
"""Preconditions, the two transactions, the three modes, and the window
record (design.md). The only place wordsworth's database and the service's
meet."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import cutover_copy_tables, cutover_copy_verify, key_audit_pg, maintenance
from .hashing import GENESIS_HASH
from .keyservice import known as keyservice_known
from .keyservice import lifecycle as keyservice_lifecycle
from .models import AuditRecord, KeyLifecycleEvent

if TYPE_CHECKING:
    from .document_keys import DocumentKeys as WordsworthDocumentKeys
    from .keys import DurableKeyProvider
    from .keyservice.doc_keys import DocumentKeys as ServiceDocumentKeys
    from .object_store import ObjectStore

log = logging.getLogger(__name__)

#: design.md "The window record" -- a constant here, not in `key_audit.py`
#: (199 lines, at the file-size cap).
CUTOVER_COPIED_ACTION = "cutover_copied"

#: design.md "Preconditions" rule 2 -- must all be empty before a real copy.
_TARGET_TABLES = ("known_documents", "document_tokens", "key_vault",
                  "pii_mappings", "document_keys")

Mode = Literal["copy", "rehearse", "verify"]
_SNAPSHOT = {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}


class CutoverRefused(Exception):
    """Exit 2: refused before copying. Never carries a value."""


class CutoverCheckFailed(Exception):
    """Exit 1: a check failed. Carries the report so the caller can print it."""

    def __init__(self, report: cutover_copy_verify.CopyReport,
                 tables: dict | None = None):
        super().__init__(f"checks failed: {report.failed_checks}")
        self.report = report
        self.tables = tables


class WordsworthCommitFailed(Exception):
    """Exit 1: wordsworth's commit failed after the service's commit
    succeeded. The runbook's answer is to recreate the service database and
    copy again -- the window cannot start from a copy wordsworth has no
    record of."""


@dataclass
class Sides:
    """One run's wiring: both sessions, the object store, both key paths.
    Built from settings in production (`cutover_copy_cli._build_sides`);
    tests build their own (design.md "Tests")."""

    wordsworth: Session
    service: Session
    objects: "ObjectStore"
    wordsworth_keys: "DurableKeyProvider"
    service_keys: "DurableKeyProvider"
    wordsworth_originals: "WordsworthDocumentKeys"
    service_originals: "ServiceDocumentKeys"


def _table_counts(service: Session) -> dict[str, int]:
    return {t: service.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
           for t in _TARGET_TABLES}


def _check_target_empty(service: Session) -> None:
    nonempty = {t: n for t, n in _table_counts(service).items() if n}
    if nonempty:
        raise CutoverRefused(f"service tables not empty: {nonempty}")


def _audit_head(session: Session) -> tuple[int, str]:
    row = session.execute(select(AuditRecord.seq, AuditRecord.hash)
                          .order_by(AuditRecord.seq.desc()).limit(1)).first()
    return (row.seq, row.hash) if row else (0, GENESIS_HASH)


def _lifecycle_head(session: Session) -> tuple[int, str]:
    row = session.execute(select(KeyLifecycleEvent.seq, KeyLifecycleEvent.hash)
                          .order_by(KeyLifecycleEvent.seq.desc()).limit(1)).first()
    return (row.seq, row.hash) if row else (0, GENESIS_HASH)


def _verify(sides: Sides) -> cutover_copy_verify.CopyReport:
    return cutover_copy_verify.verify_all(
        sides.wordsworth, sides.service, objects=sides.objects,
        wordsworth_keys=sides.wordsworth_keys, service_keys=sides.service_keys,
        wordsworth_originals=sides.wordsworth_originals,
        service_originals=sides.service_originals)


def run(sides: Sides, *, mode: Mode, actor: str | None = None) -> dict:
    """Run one mode end to end. Raises ``CutoverRefused`` (exit 2),
    ``CutoverCheckFailed`` (exit 1, carries the report) or
    ``WordsworthCommitFailed`` (exit 1); returns the JSON-able report dict
    on success."""
    # wordsworth: one REPEATABLE READ, read-only snapshot for every read
    # (design.md "Transactions and locks"); verify is read-only on both sides.
    sides.wordsworth.connection(execution_options=_SNAPSHOT)
    if mode == "verify":
        sides.service.connection(execution_options={"postgresql_readonly": True})
        report = _verify(sides)
        if not report.ok:
            raise CutoverCheckFailed(report)
        return {"mode": mode, "committed": False, **report.as_dict()}

    if mode == "copy" and not maintenance.is_on(sides.wordsworth):
        raise CutoverRefused("maintenance mode is off")

    keyservice_known.lock_registry(sides.service)
    _check_target_empty(sides.service)

    table_counts = cutover_copy_tables.copy_all(sides.wordsworth, sides.service)
    report = _verify(sides)
    lifecycle_head_seq, lifecycle_head_hash = _lifecycle_head(sides.wordsworth)
    audit_head_seq, audit_head_hash = _audit_head(sides.wordsworth)
    sides.wordsworth.commit()  # closes the read-only snapshot; nothing was written

    result = {"mode": mode, "tables": table_counts.as_dict(), "committed": False,
             **report.as_dict()}

    if mode == "rehearse" or not report.ok:
        sides.service.rollback()
        if not report.ok:
            raise CutoverCheckFailed(report, result["tables"])
        return result

    # mode == "copy", every check passed: the window event on each side, in
    # the order of design.md "Transactions and locks": append the service's,
    # append wordsworth's, commit the service, commit wordsworth.
    service_event = keyservice_lifecycle.append_lifecycle(
        sides.service, action=CUTOVER_COPIED_ACTION, actor=actor,
        payload={**table_counts.as_dict(),
                "lifecycle_head_seq": lifecycle_head_seq,
                "lifecycle_head_hash": lifecycle_head_hash,
                "audit_head_seq": audit_head_seq,
                "audit_head_hash": audit_head_hash})
    # A fresh READ COMMITTED transaction: under REPEATABLE READ the snapshot
    # would predate the chain lock (4772) and miss a head committed meanwhile.
    sides.wordsworth.connection(execution_options={
        "isolation_level": "READ COMMITTED", "postgresql_readonly": False})
    key_audit_pg.append(
        sides.wordsworth, action=CUTOVER_COPIED_ACTION, actor=actor,
        payload={**table_counts.as_dict(),
                "service_event_seq": service_event.seq,
                "service_event_hash": service_event.hash})
    sides.service.commit()
    try:
        sides.wordsworth.commit()
    except Exception as exc:
        log.error("wordsworth commit failed after the service commit succeeded")
        raise WordsworthCommitFailed(type(exc).__name__) from exc

    result["committed"] = True
    return result
