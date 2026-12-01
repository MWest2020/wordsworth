# SPDX-License-Identifier: MIT
"""Maintenance mode's writers outside a route
(key-service-cutover-maintenance-writers): the per-unit check does not become
a per-item failure, and a ``--dry-run`` still reports while maintenance is on.

The exit-75/`MaintenanceOn` tests live in `test_maintenance_writers.py`.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from reanon_helpers import anonymised_before_the_rule, new_key_provider, with_the_rule
from test_delete_cli import _make_beheerder
from wordsworth import maintenance, reprocess
from wordsworth.audit import current_state
from wordsworth.models import AuditRecord
from wordsworth.states import State


def _switch_on(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


# --- the per-unit check does not become a per-item failure ------------------

def test_reprocess_run_stops_before_the_second_unit(
        session_factory, mem_store, mem_index, fake_embedder, monkeypatch):
    kp = new_key_provider()
    doc1 = anonymised_before_the_rule(session_factory, mem_store, mem_index,
                                      fake_embedder, kp, monkeypatch,
                                      line="Eerste vergadering met Hendrik ter Braak.")
    doc2 = anonymised_before_the_rule(session_factory, mem_store, mem_index,
                                      fake_embedder, kp, monkeypatch,
                                      line="Tweede vergadering met Hendrik ter Braak.")

    real_one = reprocess.one
    calls = []

    def _one_then_switch_on(*args, **kwargs):
        outcome = real_one(*args, **kwargs)
        calls.append(args[1])
        with session_factory() as s:
            maintenance.switch_on(s, actor="auto")
            s.commit()
        return outcome

    monkeypatch.setattr(reprocess, "one", _one_then_switch_on)

    with pytest.raises(maintenance.MaintenanceOn):
        reprocess.run(session_factory, [doc1, doc2], make_anonymizer=with_the_rule(kp),
                     store=mem_store, search_index=mem_index, embedder=fake_embedder)

    assert calls == [doc1]  # the second unit's check raised before `one` ran
    with session_factory() as s:
        assert current_state(s, doc1) == State.INDEXED  # the first unit committed
        failed = s.execute(
            select(AuditRecord).where(AuditRecord.step == "reprocess_failed")
        ).first()
        assert failed is None  # outside the try: no note_failure record


def test_seal_originals_run_stops_before_the_second_unit(
        session_factory, mem_store, monkeypatch):
    from wordsworth.document_keys import DocumentKeyRecord, DocumentKeys
    from wordsworth.pipeline import ingest
    from wordsworth.seal_candidates import candidates
    from wordsworth.transit import FakeTransit
    import wordsworth.seal_originals as seal_originals_mod

    keys = DocumentKeys(lambda name: FakeTransit())
    with session_factory() as s:
        doc1 = ingest(s, mem_store, b"%PDF-1.4 eerste document, platte tekst")
        doc2 = ingest(s, mem_store, b"%PDF-1.4 tweede document, andere platte tekst")
        s.commit()
        work = candidates(s, [doc1.id, doc2.id])
    first_key, second_key = work[0].object_key, work[1].object_key

    real_seal_one = seal_originals_mod.seal_one
    calls = []

    def _seal_then_switch_on(*args, **kwargs):
        outcome = real_seal_one(*args, **kwargs)
        calls.append(args[4])  # (session, store, keys, document_id, object_key, kind)
        with session_factory() as s:
            maintenance.switch_on(s, actor="auto")
            s.commit()
        return outcome

    monkeypatch.setattr(seal_originals_mod, "seal_one", _seal_then_switch_on)

    with pytest.raises(maintenance.MaintenanceOn):
        seal_originals_mod.run(session_factory, mem_store, keys, dry_run=False)

    assert calls == [first_key]  # the second unit's check raised before `seal_one` ran
    with session_factory() as s:
        row1 = s.get(DocumentKeyRecord, first_key)
        row2 = s.get(DocumentKeyRecord, second_key)
    assert row1 is not None and row1.sealed_at is not None  # first object sealed
    assert row2 is None  # second object untouched


# --- a `--dry-run` still reports ---------------------------------------------

def test_delete_cli_dry_run_still_reports_in_maintenance(session_factory, capsys):
    from wordsworth.delete_cli import main as delete_main
    from wordsworth.object_store import InMemoryObjectStore
    from wordsworth.pipeline import register
    from wordsworth.search_index import InMemoryIndex

    KEY = "documents/" + "cf" * 32
    store, index = InMemoryObjectStore(), InMemoryIndex()
    with session_factory() as s:
        doc = register(s, KEY)
        s.flush()
        store.put(KEY, b"bytes")
        _make_beheerder(s, "operator")
        s.commit()
        doc_id = doc.id
    index.index(str(doc_id), "tekst", KEY)

    _switch_on(session_factory)

    code = delete_main([str(doc_id), "--dry-run", "--actor", "operator"],
                       session_factory=session_factory, store=store, index=index)

    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["dry_run"] is True
    assert report["results"] == [
        {"document_id": str(doc_id), "object": 1, "original_scan": 0, "text": 0,
         "renders_removed": 0, "box_maps_removed": 0, "summaries_removed": 0,
         "pseudonyms": 0, "mappings": 0, "index_entries": 1, "grants": 0,
         "keys_destroyed": 0}]
    # nothing removed, and the document is untouched -- a dry run writes nothing
    assert store.exists(KEY)
    assert index.exists(str(doc_id))
    with session_factory() as s:
        assert current_state(s, doc_id) != State.DELETED
