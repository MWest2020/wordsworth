# SPDX-License-Identifier: MIT
"""design.md "Tests": a run of each mode, including a failing one, never
prints a seeded clear value, token, or key material."""
from __future__ import annotations

import logging

from wordsworth import cutover_copy_cli, maintenance
from wordsworth.models import DocumentText
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.transit import FakeTransit

from cutover_copy_support import MAPPING_PLAINTEXT, SEALED_PLAINTEXT, make_sides, seed

_SECRETS = [MAPPING_PLAINTEXT, SEALED_PLAINTEXT.decode()]


def _fresh_sides(session_factory, keyservice_session_factory, *, corrupt=False):
    objects = InMemoryObjectStore()
    transit = FakeTransit()
    with session_factory() as s:
        seeded = seed(s, objects, transit)
        if corrupt:
            row = s.get(DocumentText, seeded.live_id)
            row.anonymized_text += " [ROGUE:deadbeef]"
        s.commit()
    sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                       wordsworth_transit=transit, service_transit=transit)
    return sides, objects, transit


def _run(argv, sides, capsys, caplog):
    with caplog.at_level(logging.DEBUG):
        code = cutover_copy_cli.main(argv, sides=sides)
    out = capsys.readouterr()
    return code, out.out + out.err + caplog.text


def _assert_clean(text: str) -> None:
    for secret in _SECRETS:
        assert secret not in text


def test_copy_run_never_prints_a_seeded_value(session_factory, keyservice_session_factory,
                                              capsys, caplog):
    sides, _, _ = _fresh_sides(session_factory, keyservice_session_factory)
    maintenance.switch_on(sides.wordsworth, actor="mark")
    sides.wordsworth.commit()
    code, text = _run(["copy", "--actor", "mark"], sides, capsys, caplog)
    assert code == 0
    _assert_clean(text)


def test_rehearse_run_never_prints_a_seeded_value(session_factory, keyservice_session_factory,
                                                   capsys, caplog):
    sides, _, _ = _fresh_sides(session_factory, keyservice_session_factory)
    code, text = _run(["rehearse", "--actor", "mark"], sides, capsys, caplog)
    assert code == 0
    _assert_clean(text)


def test_verify_run_never_prints_a_seeded_value(session_factory, keyservice_session_factory,
                                                 capsys, caplog):
    sides, objects, transit = _fresh_sides(session_factory, keyservice_session_factory)
    maintenance.switch_on(sides.wordsworth, actor="mark")
    sides.wordsworth.commit()
    code, _ = _run(["copy", "--actor", "mark"], sides, capsys, caplog)
    assert code == 0

    verify_sides = make_sides(session_factory(), keyservice_session_factory(), objects,
                              wordsworth_transit=transit, service_transit=transit)
    code, text = _run(["verify"], verify_sides, capsys, caplog)
    assert code == 0
    _assert_clean(text)


def test_a_failing_run_never_prints_a_seeded_value(session_factory, keyservice_session_factory,
                                                    capsys, caplog):
    sides, _, _ = _fresh_sides(session_factory, keyservice_session_factory, corrupt=True)
    maintenance.switch_on(sides.wordsworth, actor="mark")
    sides.wordsworth.commit()
    code, text = _run(["copy", "--actor", "mark"], sides, capsys, caplog)
    assert code == 1
    _assert_clean(text)
