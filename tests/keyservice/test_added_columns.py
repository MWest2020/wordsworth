# SPDX-License-Identifier: MIT
"""``init_schema`` adds a column to a service table that already exists
(console-share's ``grants.share_id``): ``create_all`` never would, and a
deployed service database predates the column."""
from __future__ import annotations

from sqlalchemy import inspect, text

from wordsworth.keyservice import db as keyservice_db


def _columns(engine, table):
    return {c["name"] for c in inspect(engine).get_columns(table)}


def test_an_existing_grants_table_gains_share_id_and_a_rerun_is_a_no_op(
        keyservice_session_factory, keyservice_database_url):
    engine = keyservice_db.make_engine(keyservice_database_url)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE grants DROP COLUMN share_id"))
    assert "share_id" not in _columns(engine, "grants")
    keyservice_db.init_schema(engine)
    assert "share_id" in _columns(engine, "grants")
    keyservice_db.init_schema(engine)
    assert "share_id" in _columns(engine, "grants")
    engine.dispose()
