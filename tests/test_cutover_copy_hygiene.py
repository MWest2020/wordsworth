# SPDX-License-Identifier: MIT
"""design.md "The copy never shows a value": no clear value, token or key
material in output or logs, for any mode, including a failing run."""
from __future__ import annotations

from cutover_copy_support import (BACKFILLED_PSEUDONYM, LIVE_PSEUDONYM,
                                  SEALED_PLAINTEXT, build_sides, seed)

from wordsworth import maintenance
from wordsworth.cutover_copy_cli import main
from wordsworth.keyservice.models import KeyVaultRecord as ServiceKeyVaultRecord
from wordsworth.models import PiiMapping

_FORBIDDEN_LITERALS = ("Jan Jansen", LIVE_PSEUDONYM, BACKFILLED_PSEUDONYM,
                      SEALED_PLAINTEXT.decode())


def _assert_clean(text: str, *, forbidden_urls: tuple[str, ...]):
    for forbidden in _FORBIDDEN_LITERALS + forbidden_urls:
        assert forbidden not in text, f"leaked {forbidden!r}"


def _run(argv, sides, capsys, caplog):
    code = main(argv, sides=sides)
    out = capsys.readouterr()
    text = out.out + out.err + caplog.text
    return code, text


def test_no_value_in_any_mode_including_a_failure(
        session_factory, database_url, keyservice_database_url,
        keyservice_session_factory, capsys, caplog):
    sides = build_sides(session_factory, keyservice_database_url, keyservice_session_factory)
    seed(session_factory, sides)
    urls = (database_url, keyservice_database_url)

    _, text = _run(["rehearse", "--actor", "mark"], sides, capsys, caplog)
    _assert_clean(text, forbidden_urls=urls)

    with session_factory() as ws:
        maintenance.switch_on(ws, actor="mark")
        ws.commit()
    code, text = _run(["copy", "--actor", "mark"], sides, capsys, caplog)
    assert code == 0
    _assert_clean(text, forbidden_urls=urls)

    code, text = _run(["verify"], sides, capsys, caplog)
    assert code == 0
    _assert_clean(text, forbidden_urls=urls)

    with sides.service_session_factory() as service:
        row = service.query(ServiceKeyVaultRecord).first()
        row.wrapped_material = b"x" + row.wrapped_material[1:]
        service.commit()
    code, text = _run(["verify"], sides, capsys, caplog)
    assert code == 1
    _assert_clean(text, forbidden_urls=urls)

    with session_factory() as ws:
        key_id = ws.query(PiiMapping).filter_by(pseudonym=LIVE_PSEUDONYM).one().key_id
        key = sides.key_paths.wordsworth_keys(ws).key(key_id)
    assert key.material.hex() not in text
