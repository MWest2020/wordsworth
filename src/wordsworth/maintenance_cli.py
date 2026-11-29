# SPDX-License-Identifier: MIT
"""`wordsworth-maintenance`: turn maintenance mode on, off, or report it.

A server-side console script, like `wordsworth-delete`, because `wordsworth`
(`client.py`) is the stdlib HTTP client with no database access. Run where
wordsworth's database is reachable:

    wordsworth-maintenance on --actor <who>
    wordsworth-maintenance off --actor <who>
    wordsworth-maintenance status

`--actor` is required for `on` and `off`, and recorded as the event's actor.
There is no further role check: the command removes nothing and refuses no
read, and whoever can run it already holds wordsworth's database
credentials. A usage error (`on` without `--actor`) is argparse's own
`SystemExit(2)`, before anything is written.
"""
from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import maintenance
from .models import KeyLifecycleEvent


def _status(session: Session) -> dict:
    event = session.execute(
        select(KeyLifecycleEvent)
        .where(KeyLifecycleEvent.action.in_(
            (maintenance.MAINTENANCE_ENTERED_ACTION,
             maintenance.MAINTENANCE_LEFT_ACTION)))
        .order_by(KeyLifecycleEvent.seq.desc())
        .limit(1)
    ).scalars().first()
    if event is None or event.action == maintenance.MAINTENANCE_LEFT_ACTION:
        return {"maintenance": "off", "since": None, "actor": None}
    return {"maintenance": "on", "since": event.ts.isoformat(), "actor": event.actor}


def main(argv: list[str] | None = None, *, session_factory=None) -> int:
    """Entry point. `session_factory` is overridable so a test can drive this
    exact function against a fake database instead of the real one."""
    ap = argparse.ArgumentParser(
        prog="wordsworth-maintenance",
        description="Pause or resume writes of key state (maintenance "
                    "mode), or report whether it is on.")
    sub = ap.add_subparsers(dest="command", required=True)
    on = sub.add_parser("on", help="pause writes of key state")
    on.add_argument("--actor", required=True, help="who is asking")
    off = sub.add_parser("off", help="resume writes of key state")
    off.add_argument("--actor", required=True, help="who is asking")
    sub.add_parser("status", help="report whether maintenance is on")
    args = ap.parse_args(argv)

    if session_factory is None:
        from .db import make_engine, make_session_factory

        session_factory = make_session_factory(make_engine())

    if args.command == "status":
        with session_factory() as session:
            print(json.dumps(_status(session)))
        return 0

    with session_factory() as session:
        if args.command == "on":
            maintenance.switch_on(session, actor=args.actor)
        else:
            maintenance.switch_off(session, actor=args.actor)
        session.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
