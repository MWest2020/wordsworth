# SPDX-License-Identifier: MIT
"""tasks.md "2. The command": no value, token or key in output or logs,
across every mode -- including a failing one -- run through the real
settings-driven `build_sides` (so the two database URLs, credentials and
all, are genuinely read)."""
from __future__ import annotations

from cutover_copy_fixtures import (BACKFILLED_TOKEN, MAPPING_PSEUDONYM, MINTED_TOKEN,
                                   seed)
from wordsworth import maintenance
from wordsworth.cutover_copy_cli import main
from wordsworth.cutover_copy_keys import build_sides
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.transit import FakeTransit

_FORBIDDEN = (
    "Jan Jansen",            # the seeded clear PII value
    MINTED_TOKEN,
    BACKFILLED_TOKEN,
    MAPPING_PSEUDONYM,
    (b"a" * 32).hex(),       # raw key material (active key / mapping key)
    (b"b" * 32).hex(),       # raw key material (retired key)
    "postgres:postgres@",    # the shared database-credential substring
)


def test_no_secret_appears_in_output_or_logs(
        monkeypatch, caplog, capsys, database_url, keyservice_database_url,
        session_factory, keyservice_session_factory):
    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    monkeypatch.setenv("KEYSERVICE_DATABASE_URL", keyservice_database_url)

    sides = build_sides(
        wordsworth_transit_for=lambda kek: FakeTransit(),
        service_transit_for=lambda kek: FakeTransit(),
        wordsworth_objects=InMemoryObjectStore(),
    )
    seed(sides.wordsworth_sessions, transit_for=sides.wordsworth_transit_for,
        objects=sides.wordsworth_objects)

    main(["rehearse", "--actor", "mark"], sides=sides)          # succeeds
    main(["copy", "--actor", "mark"], sides=sides)               # fails: maintenance off
    with sides.wordsworth_sessions() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    main(["copy", "--actor", "mark"], sides=sides)               # succeeds
    main(["verify"], sides=sides)                                # succeeds

    output = capsys.readouterr()
    combined = output.out + output.err + caplog.text
    for secret in _FORBIDDEN:
        assert secret not in combined, secret
