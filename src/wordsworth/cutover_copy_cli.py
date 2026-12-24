# SPDX-License-Identifier: MIT
"""``wordsworth-cutover-copy`` (design.md "Modules"): ``copy --actor``,
``rehearse --actor`` and ``verify``. ``main(argv, *, sides=None)`` -- tests
inject their own ``Sides``; the real entry point builds one from settings,
refusing before it opens anything (``keyservice.db.check_refuse_to_start``,
``check_openbao_refuse_to_start``)."""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import cutover_copy, cutover_copy_tables
from .keyservice import db as keyservice_db


#: wordsworth's settings have dev defaults; the copy must not fall back to one.
_REQUIRED_WORDSWORTH = ("WORDSWORTH_DATABASE_URL", "WORDSWORTH_OPENBAO_URL",
                        "WORDSWORTH_OPENBAO_TOKEN", "WORDSWORTH_S3_ACCESS_KEY",
                        "WORDSWORTH_S3_SECRET_KEY")


def _build_sides() -> cutover_copy.Sides:
    from . import cutover_copy_keys
    from .db import make_engine as wordsworth_make_engine
    from .db import make_session_factory as wordsworth_make_session_factory
    from .keyservice.config import settings as keyservice_settings
    from .object_store_s3 import S3ObjectStore

    for name in _REQUIRED_WORDSWORTH:  # no default fallback for the source side
        if not os.environ.get(name):
            raise keyservice_db.RefuseToStart(f"{name} is unset or empty")
    # The settings first, then rule 3, which connects to the service's database.
    keyservice_db.check_openbao_refuse_to_start(
        keyservice_settings.openbao_url, keyservice_settings.openbao_token)
    keyservice_db.check_refuse_to_start(keyservice_settings.database_url)

    # Isolation is set per transaction by cutover_copy.run, not on the engine.
    wordsworth_session = wordsworth_make_session_factory(wordsworth_make_engine())()
    service_session = keyservice_db.make_session_factory(
        keyservice_db.make_engine(keyservice_settings.database_url))()

    objects = S3ObjectStore.from_config()
    keys = cutover_copy_keys.from_settings(wordsworth_session, service_session)
    return cutover_copy.Sides(
        wordsworth=wordsworth_session, service=service_session, objects=objects,
        wordsworth_keys=keys.wordsworth_mappings, service_keys=keys.service_mappings,
        wordsworth_originals=keys.wordsworth_originals,
        service_originals=keys.service_originals)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="wordsworth-cutover-copy",
        description="Copy wordsworth's key state into the key service's "
                    "database, and verify it. Nothing switches.")
    sub = ap.add_subparsers(dest="mode", required=True)

    copy_p = sub.add_parser(
        "copy", help="copy and verify in one transaction; commits only if every check passes")
    copy_p.add_argument("--actor", required=True, help="who is asking")

    rehearse_p = sub.add_parser(
        "rehearse", help="the same copy and checks, always rolled back")
    rehearse_p.add_argument("--actor", required=True, help="who is asking")

    sub.add_parser("verify", help="the same checks against a copy that already exists")
    return ap


def main(argv: list[str] | None = None, *, sides: cutover_copy.Sides | None = None) -> int:
    args = _parser().parse_args(argv)

    try:
        if sides is None:
            sides = _build_sides()
    except keyservice_db.RefuseToStart as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        try:
            result = cutover_copy.run(sides, mode=args.mode,
                                      actor=getattr(args, "actor", None))
        except cutover_copy.CutoverRefused as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except cutover_copy.CutoverCheckFailed as exc:
            tables = {"tables": exc.tables} if exc.tables is not None else {}
            print(json.dumps({"mode": args.mode, **tables, "committed": False,
                              **exc.report.as_dict()}, default=str))
            return 1
        except cutover_copy.WordsworthCommitFailed as exc:
            print(f"wordsworth commit failed after the service's: {exc}", file=sys.stderr)
            return 1
        except cutover_copy_tables.UnknownPseudonymSource as exc:
            print(f"document_pseudonyms.source not mapped: {exc}", file=sys.stderr)
            return 1
    finally:
        sides.wordsworth.close()
        sides.service.close()

    print(json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
