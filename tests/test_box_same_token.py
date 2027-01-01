"""box-map-safety (#669): every spelling that is one token is boxed, or the
document is refused. In each refusal and each two-spelling case the STORED
spelling also stands on the page undetected, so the count alone is met.
Synthetic values only. Pure: no DB."""
from __future__ import annotations

import io

import pypdfium2 as pdfium
import pytest
from reportlab.pdfgen import canvas

from wordsworth.locate_patterns import fold, locate_pattern
from wordsworth.normalization import normalize
from wordsworth.pdf_boxes import ValueNotLocatedError, build_box_map
from wordsworth.pdf_render import render

BSN = "[BSN:aaaaaaaa]"
PERSON = "[PERSON:bbbbbbbb]"
POSTCODE = "[POSTCODE:cccccccc]"
ORG = "[ORGANIZATION:dddddddd]"


def _pdf(*lines: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for n, line in enumerate(lines):
        c.drawString(72, 780 - 20 * n, line)
    c.showPage()
    c.save()
    return buf.getvalue()


def _left(pdf: bytes, boxes) -> str:
    """The text of the rendered PDF: what a reader can still copy."""
    doc = pdfium.PdfDocument(render(pdf, boxes, {}))
    return "\n".join(p.get_textpage().get_text_range() for p in doc)


@pytest.mark.parametrize("stored, page", [
    ("123456782", "1234.56.782"), ("123456782", "1234 56 782"),
    ("123456782", "1234-56-782"), ("123456782", "1234. 56 - 782"),
    ("1234.56.782", "123456782"), ("1234.56.782", "1234-56-782"),
    ("012345672", "12345672"), ("012345672", "0123.45.672"),
    ("12345672", "012345672"), ("12345672", "0 1234-5672"),
])
def test_a_bsn_is_boxed_in_every_spelling(stored, page):
    assert normalize("BSN", stored) == normalize("BSN", page)
    pdf = _pdf(f"Nummer {page} einde", f"Ook {stored} hier")
    # Only the first was replaced: the count is met by the second line alone.
    boxes = build_box_map(pdf, f"Nummer {BSN} einde\nOok {stored} hier",
                          [(BSN, stored)])
    left = _left(pdf, boxes)
    assert not any(c.isdigit() for c in left)
    assert "Nummer" in left and "einde" in left and "hier" in left


def test_a_bsn_over_a_line_break_is_boxed_on_both_lines():
    pdf = _pdf("Nummer 1234.56.", "782 einde")
    boxes = build_box_map(pdf, f"Nummer {BSN} einde", [(BSN, "123456782")])
    left = _left(pdf, boxes)
    assert len(boxes) == 2 and not any(c.isdigit() for c in left)


@pytest.mark.parametrize("stored, page", [
    ("123456782", "1234567820"), ("123456782", "9123456782"),
    ("123456782", "123456783"), ("12345672", "0012345672"),
    ("0123456782", "123456782"),  # ten digits: never padded, another token
])
def test_another_number_is_not_the_same_bsn(stored, page):
    assert normalize("BSN", stored) != normalize("BSN", page)
    with pytest.raises(ValueNotLocatedError):
        build_box_map(_pdf(f"Nummer {page} einde"), f"Nummer {BSN} einde",
                      [(BSN, stored)])


def test_a_bsn_of_only_zeros_and_one_that_is_no_number():
    assert locate_pattern(BSN, "0", {}).count("op 000-000-000 en 0") == 2
    assert locate_pattern(BSN, "12A4", {}).count("12A4, 12.A4, 12a4") == 1


def test_a_token_inside_a_bsn_leaves_the_rest_as_it_is_written():
    # Not a number as a whole, so the BSN rule compares it literally.
    pattern = locate_pattern(BSN, f"1234-{POSTCODE}", {POSTCODE: "1234 AB"})
    assert pattern.count("nr 1234-1234 ab einde") == 1


@pytest.mark.parametrize("stored, page", [
    ("1234 AB", "1234 ab"), ("1234 AB", "1234ab"), ("1234AB", "1234 Ab"),
    ("1234 ab", "1234AB"), ("1234AB", "12 34 a b"),
])
def test_a_postcode_is_boxed_in_any_case_and_spacing(stored, page):
    assert normalize("POSTCODE", stored) == normalize("POSTCODE", page)
    pdf = _pdf(f"Adres {page} einde", f"Ook {stored} hier")
    boxes = build_box_map(pdf, f"Adres {POSTCODE} einde\nOok {stored} hier",
                          [(POSTCODE, stored)])
    left = _left(pdf, boxes)
    assert not any(c.isdigit() for c in left)
    assert "ab" not in left.lower().split() and "einde" in left


def test_a_postcode_over_a_line_break_is_boxed():
    pdf = _pdf("Adres 1234", "ab einde")
    assert len(build_box_map(pdf, f"Adres {POSTCODE} einde",
                             [(POSTCODE, "1234 AB")])) == 2


@pytest.mark.parametrize("stored, other", [
    ("Strasse", "Straße"), ("Straße", "Strasse"), ("STRASSE", "Straße")])
def test_sharp_s_and_ss_are_refused_though_the_count_is_met(stored, other):
    assert normalize("PERSON", stored) == normalize("PERSON", other)
    pdf = _pdf(f"Aanvrager {other} woont", f"Ook {stored} hier")
    with pytest.raises(ValueNotLocatedError) as exc:
        build_box_map(pdf, f"Aanvrager {PERSON} woont\nOok {stored} hier",
                      [(PERSON, stored)])
    assert (exc.value.in_anonymized, exc.value.in_positioned) == (1, 0)


def test_a_sharp_s_elsewhere_on_the_page_refuses_nothing():
    pdf = _pdf("Aanvrager Jansse woont", "In de Hauptstraße hier")
    boxes = build_box_map(pdf, f"Aanvrager {PERSON} woont", [(PERSON, "Jansse")])
    left = _left(pdf, boxes)
    assert len(boxes) == 1 and "Jansse" not in left and "stra" in left


def test_a_length_change_in_a_token_inside_a_value_is_refused():
    value = f"Stichting {PERSON}"
    assert locate_pattern(ORG, value, {PERSON: "Straße"}) is None
    pattern = locate_pattern(ORG, value, {PERSON: "Strasse"})
    page = "Stichting Straße en Stichting Strasse"
    assert pattern.missed(page, fold(page))


def test_a_ligature_is_the_same_case():
    page = "Griﬃoen en Griffioen"
    pattern = locate_pattern(PERSON, "Griffioen", {})
    assert pattern.count(page) == 1 and pattern.missed(page, fold(page))
    assert not pattern.missed("Griffioen", fold("Griffioen"))


def test_a_type_that_keeps_case_is_not_refused_over_case():
    pattern = locate_pattern("[IBAN:eeeeeeee]", "abc", {})
    assert not pattern.missed("abc ABC", fold("abc ABC"))
