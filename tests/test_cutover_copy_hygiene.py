# SPDX-License-Identifier: MIT
"""design.md "Tests": a run of each mode, including a failing one, never
prints a seeded clear value, token, key material or database password."""
from __future__ import annotations

import base64
import logging

import pytest
from sqlalchemy.engine import make_url

from wordsworth import cutover_copy_cli
from wordsworth.keys import DurableKeyProvider
from wordsworth.transit import PostgresKeyVaultStore

from cutover_copy_support import (BACKFILLED_TOKEN, LIVE_TOKEN, MAPPING_PLAINTEXT,
                                  MAPPING_PSEUDONYM, ROGUE_TOKEN, SEALED_PLAINTEXT,
                                  make_sides, seeded_sides)
from cutover_copy_support import close_sessions  # noqa: F401 -- autouse


@pytest.fixture
def run_clean(session_factory, keyservice_session_factory, database_url,
              keyservice_database_url, capsys, caplog):
    """Run the CLI on ``sides`` and assert nothing secret reached stdout,
    stderr or the logs. Returns the exit code."""
    def run(argv, sides, seeded, transit):
        with session_factory() as s:
            keys = DurableKeyProvider(PostgresKeyVaultStore(s), transit)
            materials = [keys.key(k).material
                         for k in (seeded.active_key_id, seeded.retired_key_id)]
        secrets = [MAPPING_PLAINTEXT, SEALED_PLAINTEXT.decode(), LIVE_TOKEN,
                   BACKFILLED_TOKEN, MAPPING_PSEUDONYM, ROGUE_TOKEN]
        secrets += [m.hex() for m in materials]
        secrets += [base64.b64encode(m).decode() for m in materials]
        secrets += [repr(m) for m in materials]
        secrets += [f":{make_url(u).password}@" for u in (database_url, keyservice_database_url)]
        with caplog.at_level(logging.DEBUG):
            code = cutover_copy_cli.main(argv, sides=sides)
        out = capsys.readouterr()
        text = out.out + out.err + caplog.text
        for secret in secrets:
            assert secret not in text
        return code
    return run


def test_copy_run_never_prints_a_seeded_value(
        session_factory, keyservice_session_factory, run_clean):
    sides, seeded, _, transit = seeded_sides(
        session_factory, keyservice_session_factory, maintenance_on=True)
    assert run_clean(["copy", "--actor", "mark"], sides, seeded, transit) == 0


def test_rehearse_run_never_prints_a_seeded_value(
        session_factory, keyservice_session_factory, run_clean):
    sides, seeded, _, transit = seeded_sides(session_factory, keyservice_session_factory)
    assert run_clean(["rehearse", "--actor", "mark"], sides, seeded, transit) == 0


def test_verify_run_never_prints_a_seeded_value(
        session_factory, keyservice_session_factory, run_clean):
    sides, seeded, objects, transit = seeded_sides(
        session_factory, keyservice_session_factory, maintenance_on=True)
    assert run_clean(["copy", "--actor", "mark"], sides, seeded, transit) == 0

    verify_sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                              wordsworth_transit=transit, service_transit=transit)
    assert run_clean(["verify"], verify_sides, seeded, transit) == 0


def test_a_failing_run_never_prints_a_seeded_value(
        session_factory, keyservice_session_factory, run_clean):
    sides, seeded, _, transit = seeded_sides(
        session_factory, keyservice_session_factory, corrupt=True, maintenance_on=True)
    assert run_clean(["copy", "--actor", "mark"], sides, seeded, transit) == 1
