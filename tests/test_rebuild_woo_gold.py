"""The Woo gold set: offsets in git, text rebuilt from the public PDF.

No network here: the rebuild core takes `extract` and `fetch` as arguments,
and the committed files are checked as files."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.eval.rebuild_woo_gold import (  # noqa: E402
    GoldMismatch, excerpt, fetch_pdf, rebuild)

DOCS = ROOT / "docs" / "explanation"
OFFSETS = DOCS / "meting-pii-woo-09.gold.jsonl"
HERKOMST = DOCS / "meting-pii-woo-09.herkomst.jsonl"
TYPES = {"PERSON", "ORGANIZATION", "LOCATION", "ADDRESS", "POSTCODE", "DATE_TIME",
         "EMAIL", "PHONE_NUMBER", "IBAN", "BSN"}


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _record(text: str, start: int, end: int, entities: list[dict]) -> dict:
    return {"id": "x1", "file": "a.pdf", "start": start, "end": end,
            "sha256": _sha(text[start:end]), "entities": entities}


def test_excerpt_is_cut_and_verified():
    text = "kop\nMarkt 11 te Arnhem\nstaart"
    rec = _record(text, 4, 23, [{"start": 12, "end": 18, "type": "LOCATION"}])
    part = excerpt(text, rec)
    assert part == "Markt 11 te Arnhem\n"
    assert part[12:18] == "Arnhem"


def test_a_changed_extraction_is_refused():
    rec = _record("Markt 11 te Arnhem", 0, 18, [])
    with pytest.raises(GoldMismatch, match="excerpt sha256"):
        excerpt("Markt 11 te  Arnhem", rec)   # one extra space shifts every span


def test_a_span_outside_the_excerpt_is_refused():
    rec = _record("Arnhem", 0, 6, [{"start": 2, "end": 9, "type": "LOCATION"}])
    with pytest.raises(GoldMismatch, match="outside"):
        excerpt("Arnhem", rec)


def test_rebuild_gives_the_format_pii_run_reads():
    text = "Datum 3 september 2025"
    rec = _record(text, 0, len(text), [{"start": 6, "end": 22, "type": "DATE_TIME"}])
    prov = [{"bestand": "a.pdf", "bron": "https://example.invalid/a.pdf",
             "sha256": "unused"}]
    out = rebuild([rec], prov, extract=lambda b: b.decode(),
                  fetch=lambda p: text.encode())
    assert out == [{"id": "x1", "text": text,
                    "entities": [{"start": 6, "end": 22, "type": "DATE_TIME"}]}]


def test_rebuild_refuses_a_document_without_provenance():
    rec = _record("x", 0, 1, [])
    with pytest.raises(GoldMismatch, match="no provenance"):
        rebuild([rec], [], extract=lambda b: "x", fetch=lambda p: b"")


def test_a_cached_pdf_with_other_bytes_is_refused(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"other bytes")
    prov = {"bestand": "a.pdf", "bron": "https://example.invalid/a.pdf",
            "sha256": hashlib.sha256(b"published bytes").hexdigest()}
    with pytest.raises(GoldMismatch, match="PDF sha256"):
        fetch_pdf(prov, tmp_path)


def _lines(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def test_the_committed_gold_holds_no_text():
    """Offsets and hashes only. A `text` field, or any long string value, would
    be document text in git."""
    for rec in _lines(OFFSETS):
        assert "text" not in rec
        assert set(rec) == {"id", "file", "start", "end", "sha256", "entities"}
        for e in rec["entities"]:
            assert set(e) == {"start", "end", "type"}


def test_the_committed_gold_is_well_formed():
    prov = {p["bestand"] for p in _lines(HERKOMST)}
    ids = set()
    for rec in _lines(OFFSETS):
        assert rec["id"] not in ids
        ids.add(rec["id"])
        assert rec["file"] in prov
        last = 0
        for e in rec["entities"]:
            assert e["type"] in TYPES
            assert last <= e["start"] < e["end"] <= rec["end"] - rec["start"]
            last = e["end"]


def test_every_provenance_line_says_where_and_when():
    for p in _lines(HERKOMST):
        assert p["bron"].startswith("https://")
        assert p["besluit"].startswith("https://open.gelderland.nl/")
        assert len(p["sha256"]) == 64 and p["opgehaald"].endswith("Z")
        assert p["openbaar"]


def test_a_file_listed_twice_in_provenance_is_refused():
    prov = [{"bestand": "a.pdf", "bron": "u1", "sha256": "x"},
            {"bestand": "a.pdf", "bron": "u2", "sha256": "y"}]
    with pytest.raises(GoldMismatch, match="twice"):
        rebuild([], prov, extract=lambda b: "", fetch=lambda p: b"")
