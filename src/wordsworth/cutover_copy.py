# SPDX-License-Identifier: MIT
"""The three modes (design.md "Preconditions", "Transactions and locks",
"The window record"): `copy`, `rehearse` and `verify_only`. A one-off
command, run by a person holding both environments' credentials.

`copy` refuses (exit 2, nothing written) when maintenance mode is off or
any copied service table already holds a row. It reads wordsworth under
one `REPEATABLE READ, READ ONLY` snapshot, copies and verifies inside the
service's own transaction, and -- only once every check passes -- appends
the window event on each side (the service's first, then wordsworth's,
naming the service event's `seq`/`hash`) before committing the service and
then wordsworth, in that order. `rehearse` runs the same copy and the same
checks and never commits either side; `verify` runs the checks alone,
against a copy that already exists."""
from __future__ import annotations

from sqlalchemy import func, select, text

from . import key_audit_pg, maintenance
from .cutover_copy_keys import Sides
from .cutover_copy_tables import copy_all
from .cutover_copy_verify import CopyReport
from .cutover_copy_verify import verify as verify_report
from .keyservice import known as keyservice_known
from .keyservice import lifecycle as keyservice_lifecycle
from .keyservice.models import DocumentToken, KnownDocument
from .keyservice.models import DocumentKeyRecord as ServiceDocumentKeyRecord
from .keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from .keyservice.models import PiiMapping as ServicePiiMapping
from .models import AuditRecord, KeyLifecycleEvent

#: Not in `key_audit.py` (199 lines, AGENTS.md's 200-line cap) -- design.md
#: "The window record".
CUTOVER_COPIED_ACTION = "cutover_copied"

_COPIED_TABLES = {
    "known_documents": KnownDocument,
    "document_tokens": DocumentToken,
    "key_vault": ServiceKeyVaultRecord,
    "pii_mappings": ServicePiiMapping,
    "document_keys": ServiceDocumentKeyRecord,
}


class CutoverRefused(Exception):
    """Refused before copying anything (exit 2): a precondition failed."""


class CutoverCheckFailed(Exception):
    """A check failed (exit 1); nothing is committed on either side."""

    def __init__(self, report: CopyReport):
        self.report = report
        super().__init__(f"checks failed: {', '.join(report.failed_checks)}")


class CutoverPartialCommit(Exception):
    """The service committed its `cutover_copied` event but wordsworth's own
    commit failed (exit 1): the window cannot start from a copy wordsworth
    has no record of. The runbook's answer is to recreate the service
    database and copy again."""


def _begin_snapshot(session) -> None:
    session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))


def _refuse_if_not_empty(service) -> None:
    nonempty = {}
    for name, model in _COPIED_TABLES.items():
        count = service.execute(select(func.count()).select_from(model)).scalar_one()
        if count:
            nonempty[name] = count
    if nonempty:
        raise CutoverRefused(f"service tables already hold rows: {nonempty}")


def _head(session, model) -> dict:
    row = session.execute(
        select(model.seq, model.hash).order_by(model.seq.desc()).limit(1)).first()
    return {"seq": row.seq, "hash": row.hash} if row else {"seq": None, "hash": None}


def _wordsworth_heads(session) -> dict:
    return {"key_lifecycle_head": _head(session, KeyLifecycleEvent),
           "audit_head": _head(session, AuditRecord)}


def _report_dict(mode: str, committed, counts, report: CopyReport) -> dict:
    return {
        "mode": mode,
        "committed": committed,
        "checks": {c.name: {"checked": c.checked, "failed": c.failed} for c in report.checks},
        "failed_checks": report.failed_checks,
        "unsealed_key_rows": report.unsealed_key_rows,
        "tables": counts,
    }


def _run_copy_and_verify(ws, svc, sides: Sides) -> tuple[dict, CopyReport]:
    counts = copy_all(ws, svc)
    report = verify_report(ws, svc, sides)
    return counts, report


def copy(sides: Sides, *, actor: str) -> dict:
    ws = sides.wordsworth_sessions()
    svc = sides.service_sessions()
    try:
        _begin_snapshot(ws)
        if not maintenance.is_on(ws):
            raise CutoverRefused("maintenance mode is off")
        _refuse_if_not_empty(svc)
        keyservice_known.lock_registry(svc)
        counts, report = _run_copy_and_verify(ws, svc, sides)
        if not report.ok:
            raise CutoverCheckFailed(report)

        payload = {"counts": counts, **_wordsworth_heads(ws)}
        svc_event = keyservice_lifecycle.append_lifecycle(
            svc, action=CUTOVER_COPIED_ACTION, actor=actor, payload=payload)
        svc_ref = {"seq": svc_event.seq, "hash": svc_event.hash}

        ws.rollback()  # done reading; the append below is its own, short transaction
        key_audit_pg.append(ws, action=CUTOVER_COPIED_ACTION, actor=actor,
                            payload={"counts": counts, "service_event": svc_ref})

        svc.commit()
        try:
            ws.commit()
        except Exception as exc:
            raise CutoverPartialCommit(
                "service committed its cutover_copied event, but wordsworth's "
                "own commit failed; recreate the service database and copy "
                "again") from exc
        return _report_dict("copy", True, counts, report)
    finally:
        ws.close()
        svc.close()


def rehearse(sides: Sides, *, actor: str) -> dict:
    ws = sides.wordsworth_sessions()
    svc = sides.service_sessions()
    try:
        _begin_snapshot(ws)
        _refuse_if_not_empty(svc)
        keyservice_known.lock_registry(svc)
        counts, report = _run_copy_and_verify(ws, svc, sides)
        if not report.ok:
            raise CutoverCheckFailed(report)
        return _report_dict("rehearse", False, counts, report)
    finally:
        ws.close()
        svc.close()


def verify_only(sides: Sides) -> dict:
    ws = sides.wordsworth_sessions()
    svc = sides.service_sessions()
    try:
        _begin_snapshot(ws)
        _begin_snapshot(svc)
        report = verify_report(ws, svc, sides)
        if not report.ok:
            raise CutoverCheckFailed(report)
        return _report_dict("verify", False, None, report)
    finally:
        ws.close()
        svc.close()
