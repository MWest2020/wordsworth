# SPDX-License-Identifier: MIT
"""The writers outside a route (key-service-cutover-maintenance, design.md
"Writers outside a route") refuse at their start-of-run check point, before
any write. DB-backed: skips without a Postgres.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import func, select

from wordsworth import delete_cli, maintenance, reprocess
from wordsworth.backfill_pseudonyms import run as backfill_pseudonyms_run
from wordsworth.ingest_manifest import ingest_manifest_corpus
from wordsworth.models import Base
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.search_index import InMemoryIndex
from wordsworth.seal_originals import run as seal_originals_run


def _row_counts(session_factory) -> dict:
    with session_factory() as s:
        return {t.name: s.execute(select(func.count()).select_from(t)).scalar_one()
                for t in Base.metadata.sorted_tables}


@pytest.fixture
def maintenance_on(session_factory):
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()
    return session_factory


def test_reprocess_refuses_before_any_write(maintenance_on):
    before = _row_counts(maintenance_on)
    with pytest.raises(maintenance.MaintenanceOn):
        reprocess.run(maintenance_on, [uuid4()], make_anonymizer=None, store=None)
    assert _row_counts(maintenance_on) == before


def test_backfill_pseudonyms_refuses_before_any_write(maintenance_on):
    before = _row_counts(maintenance_on)
    with pytest.raises(maintenance.MaintenanceOn):
        backfill_pseudonyms_run(maintenance_on, dry_run=False)
    assert _row_counts(maintenance_on) == before


def test_ingest_corpus_refuses_before_any_backend_is_built(
        monkeypatch, maintenance_on, database_url, tmp_path):
    """No `WORDSWORTH_OPENANONYMISER_URL`, no S3, no OpenSearch configured: a
    run that reached any backend would blow up before the assertion -- which
    is the proof that the check comes first."""
    from wordsworth import ingest_corpus

    monkeypatch.setenv("WORDSWORTH_DATABASE_URL", database_url)
    before = _row_counts(maintenance_on)
    with pytest.raises(maintenance.MaintenanceOn):
        ingest_corpus.ingest_corpus(tmp_path, "zaak")
    assert _row_counts(maintenance_on) == before


def test_ingest_manifest_refuses_before_any_backend_is_built(
        monkeypatch, maintenance_on, tmp_path):
    from test_ingest_manifest import _write_check

    monkeypatch.setenv("WORDSWORTH_BACKEND_ENV", "homelab")
    _write_check(tmp_path)
    (tmp_path / "manifest.jsonl").write_text("", encoding="utf-8")
    before = _row_counts(maintenance_on)
    with pytest.raises(maintenance.MaintenanceOn):
        ingest_manifest_corpus(tmp_path, "zaak", tmp_path / "manifest.jsonl",
                               session_factory=maintenance_on)
    assert _row_counts(maintenance_on) == before


def test_delete_cli_main_exits_75_before_any_write(maintenance_on):
    before = _row_counts(maintenance_on)
    code = delete_cli.main([str(uuid4()), "--actor", "x"],
                           session_factory=maintenance_on,
                           store=InMemoryObjectStore(), index=InMemoryIndex(),
                           issuer_labels=["x"])
    assert code == 75
    assert _row_counts(maintenance_on) == before


def test_delete_cli_dry_run_still_reports(maintenance_on, capsys):
    import json

    doc_id = str(uuid4())
    delete_cli.main([doc_id, "--dry-run", "--actor", "x"],
                    session_factory=maintenance_on,
                    store=InMemoryObjectStore(), index=InMemoryIndex(),
                    issuer_labels=["x"])
    # Not refused by maintenance -- the dry run reports (an unknown id, here)
    # rather than exiting 75.
    report = json.loads(capsys.readouterr().out)
    assert report["dry_run"] is True


def test_seal_originals_refuses_before_any_write(maintenance_on):
    before = _row_counts(maintenance_on)
    store = InMemoryObjectStore()
    with pytest.raises(maintenance.MaintenanceOn):
        seal_originals_run(maintenance_on, store, None, dry_run=False)
    assert _row_counts(maintenance_on) == before
    assert store._data == {}
