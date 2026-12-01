# SPDX-License-Identifier: MIT
"""`wordsworth-maintenance`: turn maintenance mode on or off, or report it.

A server-side console script, run where wordsworth's database is reachable,
like `wordsworth-delete` -- `wordsworth` itself (`client.py`) is the stdlib
HTTP client with no database access, so this cannot be a `wordsworth`
subcommand without a new, unneeded HTTP admin route.

This records the state (`maintenance.py`); the HTTP gate
(`wordsworth.read_gate_maintenance`) refuses a paused write over
`maintenance.refuse_if_on` -- this command-line surface does not refuse yet.

```
wordsworth-maintenance on --actor <who>
wordsworth-maintenance off --actor <who>
wordsworth-maintenance status
```

`--actor` is required for `on` and `off` and is recorded as the event's
actor; there is no further role check -- whoever can run this already holds
wordsworth's database credentials. `on`/`off` commit and exit 0 even when the
state was already the one asked for; they then write no event, and the
printed line says so (`"wrote": false`). A usage error (for example `on`
without `--actor`) is argparse's `SystemExit(2)`, and nothing is written.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import timezone

from sqlalchemy import select

from . import maintenance
from .models import KeyLifecycleEvent

_EVENT_ACTIONS = (maintenance.ENTERED_ACTION, maintenance.LEFT_ACTION)


def _latest_event(session) -> KeyLifecycleEvent | None:
    return session.execute(
        select(KeyLifecycleEvent)
        .where(KeyLifecycleEvent.action.in_(_EVENT_ACTIONS))
        .order_by(KeyLifecycleEvent.seq.desc())
        .limit(1)
    ).scalars().first()


def _state(session, *, wrote: bool | None = None) -> dict:
    event = _latest_event(session)
    on = event is not None and event.action == maintenance.ENTERED_ACTION
    state = {
        "maintenance": "on" if on else "off",
        "since": event.ts.astimezone(timezone.utc).isoformat() if event else None,
        "actor": event.actor if event else None,
    }
    if wrote is not None:
        state["wrote"] = wrote
    return state


def main(argv: list[str] | None = None, *, session_factory=None) -> int:
    """Entry point. ``session_factory`` is overridable so a test can drive
    this exact function against a fake database instead of the real one --
    the production console script calls it with none and gets the real one."""
    ap = argparse.ArgumentParser(
        prog="wordsworth-maintenance",
        description="Turn maintenance mode on or off, or report its state. "
                    "This records the state; the HTTP gate refuses a paused "
                    "write, this command-line surface does not yet.")
    sub = ap.add_subparsers(dest="command", required=True)

    on = sub.add_parser("on", help="pause writes (records the state only)")
    on.add_argument("--actor", required=True, help="who is asking")

    off = sub.add_parser("off", help="resume writes")
    off.add_argument("--actor", required=True, help="who is asking")

    sub.add_parser("status", help="report the current state")

    args = ap.parse_args(argv)

    if session_factory is None:
        from .db import make_engine, make_session_factory

        session_factory = make_session_factory(make_engine())

    with session_factory() as session:
        if args.command == "on":
            wrote = maintenance.switch_on(session, actor=args.actor)
            session.commit()
            print(json.dumps(_state(session, wrote=wrote), default=str))
        elif args.command == "off":
            wrote = maintenance.switch_off(session, actor=args.actor)
            session.commit()
            print(json.dumps(_state(session, wrote=wrote), default=str))
        else:
            print(json.dumps(_state(session), default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
