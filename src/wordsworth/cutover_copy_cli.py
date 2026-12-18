# SPDX-License-Identifier: MIT
"""`wordsworth-cutover-copy`: `copy --actor`, `rehearse --actor` and
`verify` (design.md "Output and exit codes"). A one-off command, run by a
person in a pod or shell that holds both environments' credentials for the
length of one run -- the runbook names that residual."""
from __future__ import annotations

import argparse
import json
import sys

from . import cutover_copy, cutover_copy_keys, cutover_copy_verify
from .keyservice.db import RefuseToStart, check_refuse_to_start


def _build_sides() -> cutover_copy.Sides:
    """The real `Sides`, from each side's own settings. Refuses (never
    opening a session) before building anything, exactly as design.md's
    "Where it runs" requires."""
    from .db import make_engine as wordsworth_make_engine
    from .db import make_session_factory as wordsworth_make_session_factory
    from .keyservice.config import settings as service_settings
    from .keyservice.db import make_engine as service_make_engine
    from .keyservice.db import make_session_factory as service_make_session_factory
    from .object_store import S3ObjectStore

    check_refuse_to_start(service_settings.database_url)
    key_paths = cutover_copy_keys.from_settings()
    return cutover_copy.Sides(
        wordsworth_session_factory=wordsworth_make_session_factory(wordsworth_make_engine()),
        service_session_factory=service_make_session_factory(service_make_engine()),
        key_paths=key_paths,
        objects=S3ObjectStore.from_config())


def _emit(obj: dict) -> None:
    print(json.dumps(obj, default=str))


def _checks_json(report: cutover_copy_verify.CopyReport) -> list[dict]:
    return [{"name": c.name, "checked": c.checked, "failed": c.failed} for c in report.checks]


def main(argv: list[str] | None = None, *, sides: cutover_copy.Sides | None = None) -> int:
    """Entry point. ``sides`` is overridable so a test can drive this exact
    function against fakes instead of real databases and OpenBao -- the
    production console script calls it with none and gets the real ones."""
    ap = argparse.ArgumentParser(
        prog="wordsworth-cutover-copy",
        description="Copy wordsworth's key state into the key service's "
                    "database and verify the copy. Nothing switches.")
    sub = ap.add_subparsers(dest="mode", required=True)
    copy_p = sub.add_parser("copy", help="copy, verify and commit (needs maintenance on)")
    copy_p.add_argument("--actor", required=True, help="who is asking")
    rehearse_p = sub.add_parser("rehearse", help="copy and verify, always rolled back")
    rehearse_p.add_argument("--actor", required=True, help="who is asking")
    sub.add_parser("verify", help="verify an existing copy, read-only on both sides")
    args = ap.parse_args(argv)

    try:
        if sides is None:
            sides = _build_sides()
    except RefuseToStart as exc:
        _emit({"mode": args.mode, "committed": False, "error": str(exc)})
        return 2

    try:
        if args.mode == "copy":
            result = cutover_copy.copy(sides, actor=args.actor)
        elif args.mode == "rehearse":
            result = cutover_copy.rehearse(sides, actor=args.actor)
        else:
            result = cutover_copy.verify(sides)
    except cutover_copy.CutoverRefused as exc:
        _emit({"mode": args.mode, "committed": False, "error": str(exc)})
        return 2
    except cutover_copy.CutoverCheckFailed as exc:
        _emit({"mode": args.mode, "committed": False, "checks": _checks_json(exc.report),
              "unsealed_key_rows": exc.report.unsealed_key_rows,
              "failed_checks": exc.report.failed_checks})
        return 1
    except cutover_copy.CutoverCommitSplit as exc:
        _emit({"mode": args.mode, "committed": False, "service_committed": True,
              "error": str(exc)})
        return 1

    _emit(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
