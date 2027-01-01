# SPDX-License-Identifier: MIT
"""Locate redaction values whole-word in the PDF's own positioned text
(pypdfium2, `pdf_text.positioned_text`), never by character offsets (design.md):
detection runs over this same text, by construction (pdf-redaction-locate), so
a value that was found once exists here to be found again.

pypdfium2 inserts ``\\r\\n`` between lines it detects by layout, which breaks a
literal match of a value that wraps across two lines. We therefore search a
copy of the text with every run of ``\\r``/``\\n``, and every page break,
collapsed to one space (keeping each surviving character's page and box, or
``None`` for a space), and split the matched characters back into rectangles
per page and per line, by where their vertical position jumps. What counts as
a match of a value is `locate_patterns`' to say.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from .locate_patterns import fold, locate_pattern
from .pdf_text import Char, page_chars
from .pdfium_lock import locked_pdf
from .pseudonym_registry import tokens_in


@dataclass(frozen=True)
class Rect:
    """A rectangle in PDF canvas units (points), origin bottom-left — the same
    space pypdfium2's ``get_charbox`` and reportlab's canvas both use."""

    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class Box:
    """One redaction rectangle: which page, where, and the pseudonym token it
    covers. Holds no value — see the box map's persistence contract."""

    page: int
    rect: Rect
    token: str


class ValueNotLocatedError(Exception):
    """A token occurs more often in the anonymised text than its value can be
    found, whole-word, in the positioned text — some occurrence cannot be
    boxed. Carries counts only, never the value (null-vector rule: no partial
    box map, ever)."""

    def __init__(self, token: str, in_anonymized: int, in_positioned: int):
        super().__init__(
            f"{token}: located {in_positioned} of {in_anonymized} occurrence(s)")
        self.token = token
        self.in_anonymized = in_anonymized
        self.in_positioned = in_positioned


def _flatten(chars: list[Char]) -> tuple[str, list[tuple[float, float, float, float] | None]]:
    """``chars`` with every RUN of ``\\r``/``\\n`` collapsed to one space: the
    text to search, plus each surviving character's box (``None`` for a
    space — either this one or one `page_chars` inserted — nothing is drawn
    for it on its own). A line break thus acts as a word separator, never
    joining the last word of a line to the first word of the next."""
    text: list[str] = []
    rects: list[tuple[float, float, float, float] | None] = []
    in_break = False
    for c in chars:
        if c.char in "\r\n":
            if not in_break:
                text.append(" ")
                rects.append(None)
                in_break = True
            continue
        in_break = False
        text.append(c.char)
        rects.append(c.rect)
    return "".join(text), rects


def _line_groups(boxes: list[Rect]) -> list[list[Rect]]:
    """Split consecutive char boxes into per-line runs: a new run starts when
    the vertical center jumps by more than half a character's height."""
    groups: list[list[Rect]] = []
    for box in boxes:
        if groups:
            prev = groups[-1][-1]
            prev_mid = (prev.y0 + prev.y1) / 2
            mid = (box.y0 + box.y1) / 2
            height = max(prev.y1 - prev.y0, box.y1 - box.y0, 1.0)
            if abs(mid - prev_mid) <= height / 2:
                groups[-1].append(box)
                continue
        groups.append([box])
    return groups


def _merge(boxes: list[Rect]) -> Rect:
    return Rect(
        min(b.x0 for b in boxes), min(b.y0 for b in boxes),
        max(b.x1 for b in boxes), max(b.y1 for b in boxes),
    )


def _document(pdf_bytes: bytes) -> tuple[str, list[tuple[int, Rect] | None]]:
    """The whole document as one searchable text, with each character's page
    and box. Pages are joined by one space, as `pdf_text.positioned_text` joins
    them by a line break: detection saw a value that runs on over a page break
    as one value, so it is looked for as one."""
    with locked_pdf(pdf_bytes) as pdf:
        texts: list[str] = []
        where: list[tuple[int, Rect] | None] = []
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            try:
                flat, rects = _flatten(page_chars(textpage))
            finally:
                textpage.close()
                page.close()
            if i:
                where.append(None)
            texts.append(flat)
            where.extend(None if r is None else (i, Rect(*r)) for r in rects)
        return " ".join(texts), where


def _boxes_of_match(text: str, where: list[tuple[int, Rect] | None],
                    owners: list[str]) -> list[Box]:
    """One box per run of characters with one owner on one line of one page.
    Not for a run of only spaces: there is no ink under it to hide, and pdfium
    gives some spaces a box without surface, which the render refuses. Any
    other character without surface keeps its box, and is refused there."""
    placed = [(owner, *spot, char)
              for owner, spot, char in zip(owners, where, text)
              if spot is not None]
    boxes: list[Box] = []
    for (owner, page), run in groupby(placed, key=lambda p: p[:2]):
        chars = list(run)
        for group in _line_groups([rect for _, _, rect, _ in chars]):
            line, chars = chars[:len(group)], chars[len(group):]
            if any(not char.isspace() for *_, char in line):
                boxes.append(Box(page, _merge(group), owner))
    return boxes


def build_box_map(
    pdf_bytes: bytes, anonymized_text: str, items: list[tuple[str, str]],
    inner: dict[str, str] | None = None,
) -> list[Box]:
    """The box map for ``items`` (``(token, clear_value)`` pairs) against
    ``pdf_bytes``. ``anonymized_text`` is the text the anonymizer PRODUCED —
    the count check (design.md) is: a token's literal count there must be at
    most its value's match count in the PDF's own positioned text (built from
    the same ``page_chars``, so the two never disagree about where a character
    sits or whether a space was inserted between two of pdfium's).

    ``inner`` holds the values of tokens that stand INSIDE a value of
    ``items`` (an entity detected around a token the deterministic layer had
    already placed). Such a part gets its own box, under its own token, so a
    reveal of the outer type does not show it.

    Raises :class:`ValueNotLocatedError` on the first token located fewer
    times than it occurs in ``anonymized_text``, on a token there that has no
    value in ``items`` at all, and (as 0 located) on a value the page also
    spells in a way no pattern covers — no partial box map is ever returned."""
    values = dict(items)
    for token in sorted(tokens_in(anonymized_text) - values.keys()):
        raise ValueNotLocatedError(token, anonymized_text.count(token), 0)
    text, where = _document(pdf_bytes)
    folded = fold(text)
    boxes: list[Box] = []
    for token, value in items:
        expected = anonymized_text.count(token)
        pattern = locate_pattern(token, value, inner or {})
        found = pattern.count(text) if pattern else 0
        for m in pattern.every(text) if pattern else ():
            boxes.extend(_boxes_of_match(
                m.group(), where[m.start():m.end()], pattern.owners(m, token)))
        if pattern and pattern.missed(text, folded):
            found = 0
        if found < expected:
            raise ValueNotLocatedError(token, expected, found)
    return boxes
