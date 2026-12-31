"""box-every-spelling: a value is located however the page spells it, across a
page break, and around another token -- and never by leaving part of it bare.
Synthetic values only. Pure: no DB."""
from __future__ import annotations

import io

import pypdfium2 as pdfium
import pytest
from reportlab.pdfgen import canvas

from wordsworth.locate_patterns import locate_pattern
from wordsworth.pdf_boxes import Rect, ValueNotLocatedError, _boxes_of_match, build_box_map
from wordsworth.pdf_render import render

DATE = "[DATE_TIME:aaaaaaaa]"
PERSON = "[PERSON:bbbbbbbb]"
ORG = "[ORGANIZATION:cccccccc]"
MAIL = "[EMAIL:dddddddd]"
POSTCODE = "[POSTCODE:eeeeeeee]"


def _pdf(*pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for lines in pages:
        for n, line in enumerate(lines):
            c.drawString(72, 780 - 20 * n, line)
        c.showPage()
    c.save()
    return buf.getvalue()


def _left(pdf: bytes, boxes) -> str:
    """The text of the rendered PDF: what a reader can still copy."""
    doc = pdfium.PdfDocument(render(pdf, boxes, {}))
    return "\n".join(p.get_textpage().get_text_range() for p in doc)


@pytest.mark.parametrize("page", [
    "05-06-2022", "5-6-2022", "05/06/2022", "05.06.2022", "2022-06-05",
    "20220605"])
def test_a_date_is_located_in_every_format_of_the_same_day(page):
    pdf = _pdf([f"Datum {page} verzonden"])
    boxes = build_box_map(pdf, f"Datum {DATE} verzonden", [(DATE, "2022-06-05")])
    assert len(boxes) == 1
    left = _left(pdf, boxes)
    assert page not in left and "verzonden" in left


def test_two_spellings_of_one_date_are_both_boxed():
    pdf = _pdf(["Op 5-1-2022 en op 05-01-2022 besloten"])
    boxes = build_box_map(pdf, f"Op {DATE} en op {DATE} besloten",
                          [(DATE, "05-01-2022")])
    assert len(boxes) == 2
    assert "2022" not in _left(pdf, boxes)


def test_another_day_is_not_the_same_date():
    pdf = _pdf(["Datum 14-01-2022 verzonden"])
    with pytest.raises(ValueNotLocatedError):
        build_box_map(pdf, f"Datum {DATE} verzonden", [(DATE, "13-01-2022")])


def test_a_number_that_starts_like_a_date_is_boxed_whole():
    # `date.fromisoformat("20220605-3")` is 5 June: the "-3" was left bare.
    pdf = _pdf(["Zaak 20220605-3 gesloten"])
    boxes = build_box_map(pdf, f"Zaak {DATE} gesloten", [(DATE, "20220605-3")])
    left = _left(pdf, boxes)
    assert "-3" not in left and "gesloten" in left


def test_overlapping_spellings_leave_nothing_bare():
    pdf = _pdf(["Nr 01-10-2021-10-01 einde"])
    boxes = build_box_map(pdf, f"Nr 01-10-{DATE} einde", [(DATE, "2021-10-01")])
    left = _left(pdf, boxes)
    assert "10" not in left and "01" not in left and "einde" in left


def test_a_value_over_a_page_break_is_boxed_on_both_pages():
    pdf = _pdf(["Geschreven door Jan"], ["Voorbeeld namens de gemeente"])
    boxes = build_box_map(pdf, f"Geschreven door {PERSON} namens de gemeente",
                          [(PERSON, "Jan\nVoorbeeld")])
    assert [b.page for b in boxes] == [0, 1]
    left = _left(pdf, boxes)
    assert "Jan" not in left and "Voorbeeld" not in left
    assert "Geschreven" in left and "gemeente" in left


def test_words_on_two_pages_that_are_not_the_value_stay():
    pdf = _pdf(["Geschreven door Jan"], ["Anders dan Voorbeeld"])
    with pytest.raises(ValueNotLocatedError):
        build_box_map(pdf, f"door {PERSON}", [(PERSON, "Jan\nVoorbeeld")])


def test_a_token_inside_a_value_gets_its_own_box():
    pdf = _pdf(["Van Stichting Proef 1234 AB Utrecht vandaag"])
    boxes = build_box_map(
        pdf, f"Van {ORG} vandaag",
        [(ORG, f"Stichting Proef {POSTCODE} Utrecht")], {POSTCODE: "1234 AB"})
    assert [b.token for b in boxes] == [ORG, POSTCODE, ORG]
    left = _left(pdf, boxes)
    assert not any(w in left for w in ("Stichting", "1234", "AB", "Utrecht"))
    # A reveal of the outer type leaves its boxes out: the postcode, which the
    # grant does not cover, stays hidden.
    revealed = _left(pdf, [b for b in boxes if b.token != ORG])
    assert "Stichting Proef" in revealed and "1234" not in revealed


@pytest.mark.parametrize("inner", [{}, {MAIL: ""}, {MAIL: f"x {POSTCODE}"}])
def test_a_token_inside_a_value_that_cannot_be_read_is_refused(inner):
    pdf = _pdf(["Stuur naar info@proef.example graag"])
    with pytest.raises(ValueNotLocatedError):
        build_box_map(pdf, f"Stuur {ORG} graag", [(ORG, f"naar {MAIL}")], inner)


def test_a_value_right_against_another_token_is_located():
    # The postcode detector takes "2022 AA" first; what is left of the date is
    # "16-12-", with a digit after it on the page.
    pdf = _pdf(["Op 16-12-2022 AA besloten"])
    boxes = build_box_map(pdf, f"Op {DATE}{POSTCODE} besloten",
                          [(DATE, "16-12-"), (POSTCODE, "2022 AA")])
    left = _left(pdf, boxes)
    assert "16" not in left and "2022" not in left and "besloten" in left


def test_a_word_edge_still_needs_a_whole_word():
    pdf = _pdf(["De Jansenstraat is dicht"])
    with pytest.raises(ValueNotLocatedError):
        build_box_map(pdf, f"De {PERSON} is dicht", [(PERSON, "Jansen")])


@pytest.mark.parametrize("items", [[], [(PERSON, "")], [(PERSON, " ")]])
def test_a_token_without_a_readable_value_is_refused(items):
    # Its mapping or key is gone. Skipped, the document would get a redacted
    # PDF that shows the value.
    pdf = _pdf(["Aanvrager Jansen woont hier"])
    with pytest.raises(ValueNotLocatedError) as exc:
        build_box_map(pdf, f"Aanvrager {PERSON} woont hier", items)
    assert (exc.value.in_anonymized, exc.value.in_positioned) == (1, 0)


def test_an_accent_is_located_however_it_is_encoded():
    pattern = locate_pattern(PERSON, "Ren\u00e9 Proef", {})
    assert pattern.count("door Rene\u0301 Proef en Ren\u00e9 Proef") == 2


def test_a_pattern_looks_at_the_character_before_a_later_start():
    pattern = locate_pattern(PERSON, "Jansen", {})
    assert [m.start() for m in pattern.every("Jansen, xJansen Jansen")] == [0, 16]


def test_a_space_without_surface_gets_no_box_of_its_own():
    glyph, high = Rect(5, 5, 8, 12), Rect(20, 5, 23, 12)
    point = Rect(10, 40, 10, 40)  # pdfium's box for some spaces
    where = [(0, glyph), (0, point), (0, high)]
    boxes = _boxes_of_match("a b", where, [PERSON] * 3)
    assert [b.rect for b in boxes] == [glyph, high]
    # Ink we cannot place keeps its box, and the render refuses that.
    assert len(_boxes_of_match("axb", where, [PERSON] * 3)) == 3
