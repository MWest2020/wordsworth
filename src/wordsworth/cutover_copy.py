# SPDX-License-Identifier: MIT
"""`wordsworth-cutover-copy`'s three modes (design.md "Preconditions",
"Transactions and locks", "The window record"): `copy`, `rehearse` and
`verify`. Nothing switches -- no driver and no setting changes; see
`key_operations_config` for the refusal this change leaves in place.

Log lines carry ids and counts only, never a value, a token or a key
(design.md "Output and exit codes")."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import cutover_copy_tables, cutover_copy_verify, maintenance
from . import key_audit_pg
from .cutover_copy_keys import KeyPaths
from .keyservice import known
from .keyservice import lifecycle as keyservice_lifecycle
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import AuditRecord, KeyLifecycleEvent
from .object_store import ObjectStore

log = logging.getLogger(__name__)

#: Named here, not in `key_audit.py` (199 lines against AGENTS.md's cap).
ACTION = "cutover_copied"

#: The five service tables a `copy`/`rehearse` precondition checks are empty.
_SERVICE_TABLES = (
    ("known_documents", KnownDocument),
    ("document_tokens", DocumentToken),
    ("key_vault", ServiceKeyVaultRecord),
    ("pii_mappings", ServicePiiMapping),
    ("document_keys", ServiceDocumentKeyRecord),
)

_SNAPSHOT_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"


@dataclass
class Sides:
    """Everything one run needs on both sides (design.md "Where it runs and
    what it reaches"), built once and passed down -- never rebuilt per mode."""

    wordsworth_session_factory: object
    service_session_factory: object
    key_paths: KeyPaths
    objects: ObjectStore


class CutoverRefused(Exception):
    """A precondition failed before anything was read or written (exit 2)."""


class CutoverCheckFailed(Exception):
    """A verification check failed (exit 1); carries the `CopyReport`."""

    def __init__(self, report: cutover_copy_verify.CopyReport):
        super().__init__(f"checks failed: {report.failed_checks}")
        self.report = report


class CutoverCommitSplit(Exception):
    """The service committed the copy and its event, but wordsworth's own
    commit then failed (exit 1): the two sides now disagree, and the
    runbook's answer is to recreate the service database and copy again."""


def _nonempty_tables(ssession: Session) -> dict[str, int]:
    found = {}
    for name, model in _SERVICE_TABLES:
        n = ssession.execute(select(func.count()).select_from(model)).scalar_one()
        if n:
            found[name] = n
    return found


def _check_preconditions(wsession: Session, ssession: Session, *, require_maintenance: bool) -> None:
    if require_maintenance and not maintenance.is_on(wsession):
        raise CutoverRefused("maintenance mode is off")
    nonempty = _nonempty_tables(ssession)
    if nonempty:
        raise CutoverRefused(f"service tables already hold rows: {nonempty}")


def _chain_heads(wsession: Session) -> dict:
    key_head = wsession.execute(
        select(KeyLifecycleEvent.seq, KeyLifecycleEvent.hash)
        .order_by(KeyLifecycleEvent.seq.desc()).limit(1)).first()
    audit_head = wsession.execute(
        select(AuditRecord.seq, AuditRecord.hash)
        .order_by(AuditRecord.seq.desc()).limit(1)).first()
    return {
        "wordsworth_key_lifecycle_head": dict(key_head._mapping) if key_head else None,
        "wordsworth_audit_head": dict(audit_head._mapping) if audit_head else None,
    }


def rehearse(sides: Sides, *, actor: str) -> dict:
    """The same copy and the same checks as `copy`, always rolled back.
    Needs no maintenance mode: the wordsworth read is one snapshot."""
    with sides.wordsworth_session_factory() as wsession:
        wsession.execute(text(_SNAPSHOT_SQL))
        with sides.service_session_factory() as ssession:
            known.lock_registry(ssession)
            _check_preconditions(wsession, ssession, require_maintenance=False)
            counts = cutover_copy_tables.copy_all(wsession, ssession)
            report = cutover_copy_verify.verify(wsession, ssession, sides.key_paths, sides.objects)
            ssession.rollback()
        wsession.rollback()
    log.info("cutover rehearse by %s: checks=%s failed=%s", actor,
             len(report.checks), report.failed_checks)
    if not report.ok:
        raise CutoverCheckFailed(report)
    return _result("rehearse", report, counts, committed=False)


def copy(sides: Sides, *, actor: str) -> dict:
    """Copy, verify and -- only once every check passes -- commit, writing
    one `cutover_copied` event on each side (design.md "The window record")."""
    with sides.wordsworth_session_factory() as wsession:
        wsession.execute(text(_SNAPSHOT_SQL))
        with sides.service_session_factory() as ssession:
            known.lock_registry(ssession)
            _check_preconditions(wsession, ssession, require_maintenance=True)
            counts = cutover_copy_tables.copy_all(wsession, ssession)
            report = cutover_copy_verify.verify(wsession, ssession, sides.key_paths, sides.objects)
            if not report.ok:
                ssession.rollback()
                wsession.rollback()
                log.info("cutover copy by %s: checks failed=%s", actor, report.failed_checks)
                raise CutoverCheckFailed(report)

            payload = {"counts": counts, **_chain_heads(wsession)}
            service_event = keyservice_lifecycle.append_lifecycle(
                ssession, action=ACTION, actor=actor, payload=payload)

            wsession.rollback()  # close the snapshot before wordsworth writes anything
            with sides.wordsworth_session_factory() as wappend:
                wordsworth_event = key_audit_pg.append(
                    wappend, action=ACTION, actor=actor,
                    payload={"counts": counts,
                            "service_event": {"seq": service_event.seq, "hash": service_event.hash}})
                ssession.commit()
                try:
                    wappend.commit()
                except Exception as exc:
                    log.error("cutover copy by %s: service committed, wordsworth did not", actor)
                    raise CutoverCommitSplit(
                        "service committed the copy and its event; wordsworth's own "
                        f"commit then failed: {exc}. Recreate the service database and "
                        "copy again."
                    ) from exc
    log.info("cutover copy by %s: committed, wordsworth_seq=%s service_seq=%s",
             actor, wordsworth_event.seq, service_event.seq)
    return _result("copy", report, counts, committed=True,
                   window={"wordsworth_seq": wordsworth_event.seq,
                          "service_seq": service_event.seq})


def verify(sides: Sides) -> dict:
    """The same six checks against a copy that already exists, read-only on
    both sides."""
    with sides.wordsworth_session_factory() as wsession:
        wsession.execute(text(_SNAPSHOT_SQL))
        with sides.service_session_factory() as ssession:
            report = cutover_copy_verify.verify(wsession, ssession, sides.key_paths, sides.objects)
            ssession.rollback()
        wsession.rollback()
    log.info("cutover verify: checks=%s failed=%s", len(report.checks), report.failed_checks)
    if not report.ok:
        raise CutoverCheckFailed(report)
    return _result("verify", report, {}, committed=False)


def _result(mode: str, report: cutover_copy_verify.CopyReport, tables: dict, *,
           committed: bool, window: dict | None = None) -> dict:
    out = {
        "mode": mode,
        "committed": committed,
        "checks": [{"name": c.name, "checked": c.checked, "failed": c.failed}
                   for c in report.checks],
        "unsealed_key_rows": report.unsealed_key_rows,
        "tables": tables,
    }
    if window is not None:
        out["window"] = window
    return out
