# SPDX-License-Identifier: MIT
"""Maintenance mode's writers outside a route
(key-service-cutover-maintenance-writers): the shared check's factory helper,
and the four command-line writers' exit 75, and reprocessing's `MaintenanceOn`
with no exit code (it has no `main`; the 503 is the gate change's).

Per-unit tests (the check does not become a per-item failure, and
``--dry-run``) live in `test_maintenance_writers_units.py`.
"""
from __future__ import annotations

import sys

import pytest
from sqlalchemy import text
from uuid import uuid4

from test_ingest_manifest import _put_pdf, _write_check, _write_manifest
from wordsworth import maintenance, reprocess
from reanon_helpers import anonymised_before_the_rule, new_key_provider, with_the_rule

MAINTENANCE_MESSAGE = "maintenance: writes are paused, retry later"

#: The rows a paused write could change (tasks.md §1, same set as the routes).
TABLES = ("documents", "audit_records", "pii_mappings", "document_pseudonyms",
         "document_keys", "grants", "roles", "group_roles")


def _counts(session_factory) -> dict:
    with session_factory() as s:
        return {t: s.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
               for t in TABLES}


def _switch_on(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


# --- the factory helper ------------------------------------------------------

def test_refuse_if_on_factory_raises_when_on_and_returns_when_off(session_factory):
    maintenance.refuse_if_on_factory(session_factory)  # off: returns, does not raise

    _switch_on(session_factory)
    with pytest.raises(maintenance.MaintenanceOn):
        maintenance.refuse_if_on_factory(session_factory)


# --- the four command-line writers: exit 75 ---------------------------------

def test_backfill_pseudonyms_exits_75_in_maintenance(
        session_factory, monkeypatch, capsys):
    import wordsworth.backfill_pseudonyms as backfill_mod

    monkeypatch.setattr(sys, "argv", ["wordsworth-backfill-pseudonyms"])
    monkeypatch.setattr(backfill_mod, "make_engine", lambda: object())
    monkeypatch.setattr(backfill_mod, "make_session_factory",
                        lambda engine: session_factory)
    _switch_on(session_factory)
    before = _counts(session_factory)

    rc = backfill_mod.main()

    assert rc == 75
    assert MAINTENANCE_MESSAGE in capsys.readouterr().err
    assert _counts(session_factory) == before


def test_ingest_corpus_exits_75_in_maintenance(
        tmp_path, session_factory, monkeypatch, capsys):
    import wordsworth.ingest_corpus as ingest_corpus_mod

    monkeypatch.setattr(ingest_corpus_mod, "make_engine", lambda: object())
    monkeypatch.setattr(ingest_corpus_mod, "make_session_factory",
                        lambda engine: session_factory)
    _switch_on(session_factory)
    before = _counts(session_factory)

    rc = ingest_corpus_mod.main(["--corpus-dir", str(tmp_path), "--dossier", "zaak"])

    assert rc == 75
    assert MAINTENANCE_MESSAGE in capsys.readouterr().err
    assert _counts(session_factory) == before


def test_ingest_corpus_manifest_exits_75_in_maintenance(
        tmp_path, session_factory, monkeypatch, capsys):
    import wordsworth.ingest_manifest as ingest_manifest_mod
    from wordsworth.ingest_corpus import main as ingest_corpus_main

    monkeypatch.setenv("WORDSWORTH_BACKEND_ENV", "homelab")
    _write_check(tmp_path)
    entry = _put_pdf(tmp_path, "doc.pdf", b"bytes for the maintenance test")
    _write_manifest(tmp_path, [entry])
    monkeypatch.setattr(ingest_manifest_mod, "make_engine", lambda: object())
    monkeypatch.setattr(ingest_manifest_mod, "make_session_factory",
                        lambda engine: session_factory)
    _switch_on(session_factory)
    before = _counts(session_factory)

    rc = ingest_corpus_main(["--corpus-dir", str(tmp_path), "--dossier", "zaak",
                            "--manifest", str(tmp_path / "manifest.jsonl")])

    assert rc == 75
    assert MAINTENANCE_MESSAGE in capsys.readouterr().err
    assert _counts(session_factory) == before


def test_delete_cli_exits_75_in_maintenance(session_factory, capsys):
    from wordsworth.delete_cli import main as delete_main
    from wordsworth.object_store import InMemoryObjectStore
    from wordsworth.search_index import InMemoryIndex

    store, index = InMemoryObjectStore(), InMemoryIndex()
    _switch_on(session_factory)
    before = _counts(session_factory)

    rc = delete_main([str(uuid4()), "--actor", "operator"],
                     session_factory=session_factory, store=store, index=index,
                     issuer_labels=["operator"])

    assert rc == 75
    assert MAINTENANCE_MESSAGE in capsys.readouterr().err
    assert _counts(session_factory) == before


def test_seal_originals_exits_75_in_maintenance(session_factory, mem_store, capsys):
    from wordsworth.document_keys import DocumentKeys
    from wordsworth.pipeline import ingest
    from wordsworth.seal_originals import main as seal_originals_main
    from wordsworth.transit import FakeTransit

    keys = DocumentKeys(lambda name: FakeTransit())
    with session_factory() as s:
        doc = ingest(s, mem_store, b"%PDF-1.4 plaintext maintenance marker")
        s.commit()
        object_key = doc.object_key
    before_bytes = mem_store.get_raw(object_key)
    _switch_on(session_factory)
    before = _counts(session_factory)

    rc = seal_originals_main([], session_factory=session_factory, store=mem_store, keys=keys)

    assert rc == 75
    assert MAINTENANCE_MESSAGE in capsys.readouterr().err
    assert _counts(session_factory) == before
    assert mem_store.get_raw(object_key) == before_bytes  # untouched, not sealed


# --- reprocessing: no `main`, no exit code; raises `MaintenanceOn` ----------

def test_reprocess_run_raises_maintenance_on(
        session_factory, mem_store, mem_index, fake_embedder, monkeypatch):
    kp = new_key_provider()
    doc_id = anonymised_before_the_rule(session_factory, mem_store, mem_index,
                                        fake_embedder, kp, monkeypatch)
    _switch_on(session_factory)
    before = _counts(session_factory)

    with pytest.raises(maintenance.MaintenanceOn):
        reprocess.run(session_factory, [doc_id], make_anonymizer=with_the_rule(kp),
                     store=mem_store, search_index=mem_index, embedder=fake_embedder)

    assert _counts(session_factory) == before
