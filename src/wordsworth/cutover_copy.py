# SPDX-License-Identifier: MIT
"""Preconditions, the two transactions, the three modes and the window
record (design.md). Run by a person, in a pod or shell that holds both
environments' credentials for the length of one run -- the runbook's
residual (design.md "Rejected": no bulk route on the service's HTTP API)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from . import key_audit_pg, maintenance
from .cutover_copy_keys import KeyPaths
from .cutover_copy_tables import copy_all, table_counts
from .cutover_copy_verify import CopyReport, verify as run_checks
from .hashing import GENESIS_HASH
from .keyservice import db as keyservice_db
from .keyservice import known as keyservice_known
from .keyservice import lifecycle as keyservice_lifecycle
from .models import AuditRecord
from .models import KeyLifecycleEvent as WsLifecycleEvent
from .object_store import ObjectStore

#: design.md "The window record".
ACTION = "cutover_copied"


class CutoverRefused(Exception):
    """A precondition failed before anything was read or written (exit 2)."""


@dataclass
class Sides:
    """Both environments' sessions and keys, for one run. ``service_*``
    settings are carried as data (not read from the environment) so
    ``check_refuse_to_start``/``check_openbao_refuse_to_start`` can be
    exercised against a deliberately-wrong database in a test, not only
    against whatever happens to be in ``os.environ``."""

    wordsworth_session_factory: sessionmaker
    service_session_factory: sessionmaker
    key_paths: KeyPaths
    objects: ObjectStore
    service_database_url: str
    service_openbao_url: str = ""
    service_openbao_token: str = ""


def _refuse_to_start(sides: Sides) -> None:
    """design.md "Where it runs and what it reaches": the same rules the
    service itself uses at startup, run here before anything is opened."""
    keyservice_db.check_refuse_to_start(sides.service_database_url)
    keyservice_db.check_openbao_refuse_to_start(
        sides.service_openbao_url, sides.service_openbao_token)


def _check_target_empty(service_session: Session) -> None:
    nonempty = {name: n for name, n in table_counts(service_session).items() if n}
    if nonempty:
        raise CutoverRefused(f"service tables already hold rows: {nonempty}")


def _check_maintenance_on(ws_session: Session) -> None:
    if not maintenance.is_on(ws_session):
        raise CutoverRefused("maintenance mode is off")


def _open_snapshot(session_factory: sessionmaker) -> Session:
    """One ``REPEATABLE READ``, read-only transaction for every read."""
    session = session_factory()
    session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    return session


def _lifecycle_head(session: Session) -> tuple[int | None, str]:
    row = session.execute(select(WsLifecycleEvent.seq, WsLifecycleEvent.hash)
                          .order_by(WsLifecycleEvent.seq.desc()).limit(1)).first()
    return (row.seq, row.hash) if row else (None, GENESIS_HASH)


def _audit_head(session: Session) -> tuple[int | None, str]:
    row = session.execute(select(AuditRecord.seq, AuditRecord.hash)
                          .order_by(AuditRecord.seq.desc()).limit(1)).first()
    return (row.seq, row.hash) if row else (None, GENESIS_HASH)


def _as_dict(mode: str, report: CopyReport, tables: dict | None, *,
            committed: bool, error: str | None = None) -> dict[str, Any]:
    result = {
        "mode": mode,
        "checks": {name: {"checked": r.checked, "failed": r.failed}
                  for name, r in report.checks.items()},
        "failed_checks": report.failed_checks,
        "unsealed_key_rows": report.unsealed_key_rows,
        "tables": tables,
        "ok": report.ok,
        "committed": committed,
    }
    if error:
        result["error"] = error
    return result


def copy(sides: Sides, *, actor: str) -> dict[str, Any]:
    _refuse_to_start(sides)
    with sides.service_session_factory() as service_session:
        _check_target_empty(service_session)
        with sides.wordsworth_session_factory() as snapshot:
            _check_maintenance_on(snapshot)
            keyservice_known.lock_registry(service_session)
            tables = copy_all(snapshot, service_session)
            report = run_checks(snapshot, service_session, sides.key_paths, sides.objects)
            if not report.ok:
                service_session.rollback()
                return _as_dict("copy", report, tables, committed=False)
            lifecycle_head = _lifecycle_head(snapshot)
            audit_head = _audit_head(snapshot)
            snapshot.rollback()  # the snapshot is read-only; its own event needs a fresh transaction

        service_event = keyservice_lifecycle.append_lifecycle(
            service_session, action=ACTION, actor=actor,
            payload={"counts": tables, "lifecycle_head_seq": lifecycle_head[0],
                     "lifecycle_head_hash": lifecycle_head[1],
                     "audit_head_seq": audit_head[0], "audit_head_hash": audit_head[1]})

        with sides.wordsworth_session_factory() as event_session:
            key_audit_pg.append(
                event_session, action=ACTION, actor=actor,
                payload={"counts": tables, "service_event_seq": service_event.seq,
                        "service_event_hash": service_event.hash})
            service_session.commit()
            try:
                event_session.commit()
            except Exception as exc:
                return _as_dict(
                    "copy", report, tables, committed=False,
                    error=f"service committed but wordsworth's commit failed ({exc}); "
                          "recreate the service database and copy again")
        return _as_dict("copy", report, tables, committed=True)


def rehearse(sides: Sides, *, actor: str) -> dict[str, Any]:
    _refuse_to_start(sides)
    with sides.service_session_factory() as service_session:
        _check_target_empty(service_session)
        with sides.wordsworth_session_factory() as snapshot:
            keyservice_known.lock_registry(service_session)
            tables = copy_all(snapshot, service_session)
            report = run_checks(snapshot, service_session, sides.key_paths, sides.objects)
            snapshot.rollback()
        service_session.rollback()
        return _as_dict("rehearse", report, tables, committed=False)


def verify_only(sides: Sides) -> dict[str, Any]:
    _refuse_to_start(sides)
    with sides.service_session_factory() as service_session:
        with sides.wordsworth_session_factory() as snapshot:
            report = run_checks(snapshot, service_session, sides.key_paths, sides.objects)
            tables = table_counts(service_session)
            snapshot.rollback()
        service_session.rollback()
        return _as_dict("verify", report, tables, committed=False)
