# SPDX-License-Identifier: MIT
"""`wordsworth-cutover-copy`: copy wordsworth's key state into the key
service's database and verify it, rehearse that without committing, or
verify a copy that already exists (design.md "Output and exit codes").

```bash
wordsworth-cutover-copy copy --actor <who>
wordsworth-cutover-copy rehearse --actor <who>
wordsworth-cutover-copy verify
```

One JSON object on stdout every time -- mode, per-check `checked`/`failed`,
`unsealed_key_rows`, the tables copied with counts, and `committed` (true
only for a successful `copy`). Nothing else is printed; no value, token or
key ever appears in it. Exit 0: every check passed (and `copy` committed).
Exit 1: a check failed, or the final commit failed. Exit 2: refused before
copying anything -- a setting missing, the same database, maintenance off,
or a non-empty target."""
from __future__ import annotations

import argparse
import json
import sys

from . import cutover_copy
from .cutover_copy_keys import Sides, build_sides
from .keyservice.db import RefuseToStart


def _print(payload: dict) -> None:
    print(json.dumps(payload, default=str))


def main(argv: list[str] | None = None, *, sides: Sides | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="wordsworth-cutover-copy",
        description="Copy wordsworth's key state into the key service's "
                    "database and verify it, rehearse without committing, "
                    "or verify an existing copy.")
    sub = ap.add_subparsers(dest="mode", required=True)
    for name in ("copy", "rehearse"):
        p = sub.add_parser(name)
        p.add_argument("--actor", required=True, help="who is asking")
    sub.add_parser("verify")
    args = ap.parse_args(argv)

    if sides is None:
        try:
            sides = build_sides()
        except RefuseToStart as exc:
            _print({"mode": args.mode, "committed": False, "error": str(exc)})
            return 2

    try:
        if args.mode == "copy":
            report = cutover_copy.copy(sides, actor=args.actor)
        elif args.mode == "rehearse":
            report = cutover_copy.rehearse(sides, actor=args.actor)
        else:
            report = cutover_copy.verify_only(sides)
    except cutover_copy.CutoverRefused as exc:
        _print({"mode": args.mode, "committed": False, "error": str(exc)})
        return 2
    except cutover_copy.CutoverCheckFailed as exc:
        _print({"mode": args.mode, "committed": False,
               "failed_checks": exc.report.failed_checks, "error": str(exc)})
        return 1
    except cutover_copy.CutoverPartialCommit as exc:
        _print({"mode": args.mode, "committed": "partial", "error": str(exc)})
        return 1

    _print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
