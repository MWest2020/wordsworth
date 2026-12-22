# SPDX-License-Identifier: MIT
"""``wordsworth-cutover-copy``: copy wordsworth's key state into the key
service's database and verify it, or rehearse the copy, or verify an
existing one (design.md "Output and exit codes").

``sides`` is overridable so a test can drive this exact function against
fakes instead of the real databases/OpenBao -- the production console
script calls it with none of them and builds everything from settings."""
from __future__ import annotations

import argparse
import json
import sys

from .cutover_copy import CutoverRefused, Sides, copy, rehearse, verify_only
from .keyservice.db import RefuseToStart


def _build_sides() -> Sides:
    from .cutover_copy_keys import build_key_paths
    from .db import make_engine, make_session_factory
    from .keyservice import config as keyservice_config
    from .keyservice import db as keyservice_db
    from .object_store import S3ObjectStore

    wordsworth_session_factory = make_session_factory(make_engine())
    service_session_factory = keyservice_db.make_session_factory(
        keyservice_db.make_engine())
    return Sides(
        wordsworth_session_factory=wordsworth_session_factory,
        service_session_factory=service_session_factory,
        key_paths=build_key_paths(),
        objects=S3ObjectStore.from_config(),
        service_database_url=keyservice_config.settings.database_url,
        service_openbao_url=keyservice_config.settings.openbao_url,
        service_openbao_token=keyservice_config.settings.openbao_token)


def main(argv: list[str] | None = None, *, sides: Sides | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="wordsworth-cutover-copy",
        description="Copy wordsworth's key vault, mappings, document keys, "
                    "token registry and known documents into the key "
                    "service's database, and verify the copy.")
    sub = ap.add_subparsers(dest="mode", required=True)

    copy_p = sub.add_parser("copy", help="copy and verify, commit on success")
    copy_p.add_argument("--actor", required=True, help="who is asking")

    rehearse_p = sub.add_parser("rehearse", help="the same copy and checks, always rolled back")
    rehearse_p.add_argument("--actor", required=True, help="who is asking")

    sub.add_parser("verify", help="the same checks against an existing copy, read-only")

    args = ap.parse_args(argv)

    if sides is None:
        sides = _build_sides()

    try:
        if args.mode == "copy":
            result = copy(sides, actor=args.actor)
        elif args.mode == "rehearse":
            result = rehearse(sides, actor=args.actor)
        else:
            result = verify_only(sides)
    except (CutoverRefused, RefuseToStart) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2, default=str))
    if args.mode == "copy":
        return 0 if result["committed"] else 1
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
