# SPDX-License-Identifier: MIT
"""No value, token or key in cutover-copy output or logs (design.md "Output
and exit codes"): a run of each mode, including a failing one, must never
let a seeded clear value, a token, key material or either database's
password leak into stdout or the log."""
from __future__ import annotations

import logging

from cutover_copy_fixtures import build_sides, fake_key_paths, seed_clean
from sqlalchemy.engine import make_url

from wordsworth import maintenance
from wordsworth.cutover_copy_cli import main
from wordsworth.keyservice.models import KnownDocument
from wordsworth.object_store import InMemoryObjectStore


def _leaked(haystack: str, secrets: list[str]) -> list[str]:
    return [s for s in secrets if s and s in haystack]


def test_no_secret_leaks_in_output_or_logs(session_factory, keyservice_session_factory,
                                           database_url, keyservice_database_url,
                                           capsys, caplog):
    key_paths = fake_key_paths()
    objects = InMemoryObjectStore()
    seed = seed_clean(session_factory, objects, key_paths)
    secrets = [
        "waarde voor [PERSON:aaaaaaaa]", "waarde voor [PERSON:bbbbbbbb]",
        seed["minted_token"], seed["backfilled_token"], "plain pdf bytes",
        make_url(database_url).password or "", make_url(keyservice_database_url).password or "",
        key_paths.wordsworth_transit._kek.hex(),
    ]

    with session_factory() as wsession:
        maintenance.switch_on(wsession, actor="mark")
        wsession.commit()
    sides = build_sides(session_factory, keyservice_session_factory,
                        key_paths=key_paths, objects=objects)

    caplog.set_level(logging.DEBUG)

    assert main(["rehearse", "--actor", "mark"], sides=sides) == 0
    assert not _leaked(capsys.readouterr().out, secrets)

    assert main(["copy", "--actor", "mark"], sides=sides) == 0
    assert not _leaked(capsys.readouterr().out, secrets)

    assert main(["verify"], sides=sides) == 0
    assert not _leaked(capsys.readouterr().out, secrets)

    # A failing run: change a row after the copy, then verify again.
    with keyservice_session_factory() as ssession:
        row = ssession.get(KnownDocument, seed["live_id"])
        row.domain = "changed"
        ssession.commit()

    assert main(["verify"], sides=sides) == 1
    assert not _leaked(capsys.readouterr().out, secrets)

    assert not _leaked(caplog.text, secrets)
