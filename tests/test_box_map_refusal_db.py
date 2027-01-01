"""box-map-safety (#668): a refused recompute leaves no servable box map.
DB-backed: runs against a real Postgres. Synthetic values only."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy import select

from wordsworth import pseudonym_registry
from wordsworth.api import create_app
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.mapping_store import InMemoryMappingStore
from wordsworth.models import AuditRecord, BoxMap, DocumentText
from wordsworth.pdf_redaction import (NO_BOX_MAP, box_map_status,
                                      compute_box_map, current_lists_hash)
from wordsworth.pipeline import ingest
from wordsworth.pseudonymizer import Pseudonymizer

LINE = "Aanvrager Voorbeeld en Tweede hier"


def _pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 780, LINE)
    c.showPage()
    c.save()
    return buf.getvalue()


class _Runs:
    """One document, and runs over it that each found other values."""

    def __init__(self, session, store):
        self.session, self.pdf = session, _pdf()
        self.kp, self.mappings = InMemoryKeyProvider(), InMemoryMappingStore()
        minter = Pseudonymizer(self.kp, self.mappings)
        self.first = minter.pseudonym("PERSON", "Voorbeeld")
        # The page has "Tweede": this value cannot be located there.
        self.extra = minter.pseudonym("PERSON", "Tweede Naam")
        self.id = ingest(session, store, self.pdf).id
        session.flush()

    def run(self, text: str) -> BoxMap | None:
        self.session.merge(DocumentText(document_id=self.id, anonymized_text=text))
        pseudonym_registry.register(self.session, self.id, text)
        self.session.flush()
        return compute_box_map(self.session, self.id, self.pdf, text,
                               current_lists_hash(), self.kp, self.mappings)

    def run_one(self) -> BoxMap | None:
        return self.run(f"Aanvrager {self.first} en Tweede hier")

    def run_two(self) -> BoxMap | None:
        return self.run(f"Aanvrager {self.first} en {self.extra} hier")


def _status(session, document_id):
    return box_map_status(session, document_id, current_lists_hash())


def test_a_refused_second_run_leaves_no_map(session_factory, mem_store):
    with session_factory() as s:
        runs = _Runs(s, mem_store)
        assert runs.run_one() is not None
        s.commit()
        assert _status(s, runs.id)[1] is None
        assert runs.run_two() is None
        s.commit()
    with session_factory() as s:
        assert _status(s, runs.id) == (None, NO_BOX_MAP)
        steps = s.scalars(select(AuditRecord.step).where(
            AuditRecord.document_id == runs.id)).all()
        assert steps.count("value-not-located") == 1


def test_the_removal_and_the_record_are_one_transaction(session_factory, mem_store):
    with session_factory() as s:
        runs = _Runs(s, mem_store)
        runs.run_one()
        s.commit()
        assert runs.run_two() is None
        s.rollback()
    with session_factory() as s:
        assert _status(s, runs.id)[1] is None
        assert s.scalar(select(AuditRecord).where(
            AuditRecord.document_id == runs.id,
            AuditRecord.step == "value-not-located")) is None


def test_a_later_run_that_locates_everything_makes_a_map_again(
        session_factory, mem_store):
    with session_factory() as s:
        runs = _Runs(s, mem_store)
        runs.run_one()
        runs.run_two()
        assert runs.run_one() is not None
        s.commit()
        assert _status(s, runs.id)[1] is None


def test_the_route_stops_serving_the_cached_pdf(session_factory, mem_store):
    with session_factory() as s:
        runs = _Runs(s, mem_store)
        runs.run_one()
        s.commit()
        client = TestClient(create_app(session_factory=session_factory,
                                       store=mem_store, key_provider=runs.kp))
        url = f"/documents/{runs.id}/redacted.pdf"
        assert client.get(url).status_code == 200  # and now in the cache
        runs.run_two()
        s.commit()
        r = client.get(url)
        assert r.status_code == 409 and "no box map" in r.json()["detail"]
