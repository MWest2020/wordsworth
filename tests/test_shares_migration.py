# SPDX-License-Identifier: MIT
"""``grants.share_id`` (console-share-service, task 1): nullable, additive,
NULL for every grant issued over the existing surfaces."""
from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import text

from wordsworth.api import create_app
from wordsworth.db import init_schema, make_engine
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit import JsonlKeyLifecycleAudit
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.models import Document, GrantRecord

DOC = "8b4ad8ad-123b-406a-bdfa-4b30aed9199b"


def _heeft_kolom(engine, tabel: str, kolom: str) -> bool:
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :k"), {"t": tabel, "k": kolom}
        ).scalar() is not None


def test_a_database_whose_grants_table_lacks_it_gains_the_column(
        session_factory, database_url):
    engine = make_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE grants DROP COLUMN share_id"))
    assert not _heeft_kolom(engine, "grants", "share_id")
    init_schema(engine, attempts=1)
    assert _heeft_kolom(engine, "grants", "share_id")


def test_a_grant_issued_through_the_api_has_it_null(session_factory, tmp_path):
    with session_factory() as s:
        s.add(Document(id=UUID(DOC), object_key=f"test/{DOC}.pdf"))
        s.commit()
    client = TestClient(create_app(
        session_factory=session_factory, key_provider=InMemoryKeyProvider(),
        grant_store_factory=PostgresGrantStore,
        key_audit=JsonlKeyLifecycleAudit(tmp_path / "k.jsonl")))
    r = client.post("/grants", json={"recipient": "r", "ppl": 1, "document_id": DOC})
    assert r.status_code == 201, r.text
    with session_factory() as s:
        row = s.get(GrantRecord, r.json()["grant_id"])
        assert row.share_id is None
