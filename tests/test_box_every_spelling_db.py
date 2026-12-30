"""box-every-spelling through `compute_box_map` (DB): what it looks up for a
token, and what it refuses. Synthetic values only."""
from __future__ import annotations

import io

from reportlab.pdfgen import canvas
from sqlalchemy import select

from wordsworth import pseudonym_registry
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.mapping_store import InMemoryMappingStore
from wordsworth.models import AuditRecord, BoxMap
from wordsworth.pdf_redaction import compute_box_map
from wordsworth.pipeline import ingest
from wordsworth.pseudonymizer import Pseudonymizer


def _pdf(line: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 780, line)
    c.showPage()
    c.save()
    return buf.getvalue()


def _compute(session, mem_store, line, text, kp, mappings):
    pdf = _pdf(line)
    doc = ingest(session, mem_store, pdf)
    session.flush()
    pseudonym_registry.register(session, doc.id, text)
    session.flush()
    return doc.id, compute_box_map(session, doc.id, pdf, text, None, kp, mappings)


def _refusal(session, document_id) -> dict:
    return session.execute(select(AuditRecord).where(
        AuditRecord.document_id == document_id,
        AuditRecord.step == "value-not-located")).scalar_one().payload


def test_a_date_first_stored_in_another_format_is_boxed(session_factory, mem_store):
    kp, mappings = InMemoryKeyProvider(), InMemoryMappingStore()
    p = Pseudonymizer(kp, mappings)
    first = p.pseudonym("DATE_TIME", "2022-06-05")  # another document's spelling
    token = p.pseudonym("DATE_TIME", "05-06-2022")
    assert token == first
    with session_factory() as s:
        _, box_map = _compute(s, mem_store, "Datum 05-06-2022 besluit",
                              f"Datum {token} besluit", kp, mappings)
        assert [row["token"] for row in box_map.boxes] == [token]


def test_a_token_inside_a_value_is_looked_up(session_factory, mem_store):
    kp, mappings = InMemoryKeyProvider(), InMemoryMappingStore()
    p = Pseudonymizer(kp, mappings)
    inner = p.pseudonym("EMAIL", "info@proef.example")
    outer = p.pseudonym("ORGANIZATION", f"Stichting Proef {inner}")
    with session_factory() as s:
        _, box_map = _compute(
            s, mem_store, "Van Stichting Proef info@proef.example vandaag",
            f"Van {outer} vandaag", kp, mappings)
        assert [row["token"] for row in box_map.boxes] == [outer, inner]


def test_a_token_whose_mapping_is_gone_refuses_the_document(session_factory, mem_store):
    kp, mappings = InMemoryKeyProvider(), InMemoryMappingStore()
    token = Pseudonymizer(kp, mappings).pseudonym("PERSON", "Voorbeeld")
    with session_factory() as s:
        doc_id, box_map = _compute(s, mem_store, "Aanvrager Voorbeeld hier",
                                   f"Aanvrager {token} hier", kp,
                                   InMemoryMappingStore())
        assert box_map is None and s.get(BoxMap, doc_id) is None
        assert _refusal(s, doc_id) == {
            "pii_type": "PERSON", "in_anonymized": 1, "in_positioned": 0}
