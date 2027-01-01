# SPDX-License-Identifier: MIT
"""The pattern that finds a redaction value again on the page.

The mapping store keeps the FIRST spelling of a token, from whichever document
came first, while the token itself is derived from the normalised value. So the
page may spell the value differently from the stored one. The rule every pattern
here keeps: it matches at least every text the anonymizer can have replaced by
this token (box-every-spelling, design.md). Matching more only paints more;
matching less is what the count check in `pdf_boxes` refuses.

Per type, as `normalization.RULES` compares values: casefold types ignore case,
POSTCODE ignores case and whitespace, BSN ignores dots, dashes, whitespace and
the zeros that pad it to nine digits, dates match in every numeric format the
date rule reads as the same day, anything else is exact but for how an accent is
encoded. Words may be apart by any whitespace, or none, because a line or page
break can stand between them.

One case no pattern covers: a character that folds to more than one (``ß`` and
``ss``, the ligature ``ﬁ`` and ``fi``) is one token in both spellings. It is
refused, in the value (`locate_pattern`) and on the page (`Located.missed`).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Iterator

from .normalization import RULES, _bsn, _casefold, _date, _postcode, normalize
from .pseudonymizer import _PSEUDONYM_RE, label_of


@dataclass(frozen=True)
class Located:
    """A compiled pattern, and which token owns each of its named groups: a
    token that stood inside the value keeps its own token on its own box."""

    regex: re.Pattern[str]
    inner: dict[str, str]
    #: Whether any part of the value is compared without regard to case.
    folds: bool = False

    def every(self, text: str) -> Iterator[re.Match[str]]:
        """Every match, overlapping ones too. Two spellings of one date can
        overlap ("01-10-2021-10-01"); taking the first and going on after it
        would leave the rest of the other one unpainted."""
        m = self.regex.search(text)
        while m:
            yield m
            m = self.regex.search(text, m.start() + 1)

    def count(self, text: str) -> int:
        """How many matches stand apart: overlapping ones are one place."""
        return sum(1 for _ in self.regex.finditer(text))

    def missed(self, text: str, folded: str) -> bool:
        """Whether ``folded`` (`fold` of ``text``) has the value more often than
        ``text`` itself: then the page also spells it in a way this pattern does
        not see, and the count check alone could be met by the other places."""
        return self.folds and self.count(folded) > self.count(text)

    def owners(self, match: re.Match[str], token: str) -> list[str]:
        """The token each character of ``match`` belongs to."""
        out = [token] * (match.end() - match.start())
        for group, owner in self.inner.items():
            start, end = match.span(group)
            out[start - match.start():end - match.start()] = [owner] * (end - start)
        return out


def fold(text: str) -> str:
    """``text`` as the casefold rule compares it."""
    return unicodedata.normalize("NFC", text).casefold()


def _ignores_case(label: str) -> bool:
    return RULES.get(label) in (_casefold, _postcode)


def _fold_changes_length(value: str) -> bool:
    return any(len(c.casefold()) != 1 for c in unicodedata.normalize("NFC", value))


def _char(c: str) -> str:
    """One character, composed or decomposed: normalisation compares NFC."""
    apart = unicodedata.normalize("NFD", c)
    return re.escape(c) if apart == c else f"(?:{re.escape(c)}|{re.escape(apart)})"


def _words(value: str) -> str:
    return r"\s*".join("".join(map(_char, unicodedata.normalize("NFC", w)))
                       for w in value.split())


def _number(n: int) -> str:
    """A day or month as `strptime` reads it: padded with a zero, a space, or not."""
    return str(n) if n > 9 else rf"[0\s]?{n}"


def _date_spellings(value: str) -> str | None:
    """Every numeric spelling `normalization._date` reads as the same day, or
    None when the value is no such date (then only its own text counts)."""
    # Not `date.fromisoformat`: it reads "20220113-1" as 13 January and drops
    # the "-1", and a pattern built from that left those characters visible.
    iso = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})",
                       normalize("DATE_TIME", value))
    if iso is None:
        return None
    y, m, d = iso[1], _number(int(iso[2])), _number(int(iso[3]))
    return "|".join([rf"{y}-{m}-{d}", rf"{d}-{m}-{y}", rf"{d}/{m}/{y}",
                     rf"{d}\.{m}\.{y}", rf"{y}{m}{d}"])


def _bsn_spellings(value: str) -> str | None:
    """Every spelling `normalization._bsn` reads as the same number, or None
    when the value is no number (then only its own text counts)."""
    number = normalize("BSN", value)
    if not number.isdigit():
        return None
    # Longer than nine digits is never padded: then its zeros are its own.
    digits = number if len(number) > 9 else number.lstrip("0") or "0"
    padding = max(0, 9 - len(digits))
    sep = r"[.\s-]*"
    return rf"(?:0{sep}){{0,{padding}}}" + sep.join(map(re.escape, digits))


def _body(label: str, value: str, whole: bool = True) -> str:
    """The pattern for a value with no token inside it. Not ``whole``: a part of
    a value that has one, which the BSN rule does not read as a number."""
    rule = RULES.get(label)
    if rule is _postcode:
        chars = "".join(unicodedata.normalize("NFC", value).split())
        return "(?i:" + r"\s*".join(map(_char, chars)) + ")"
    if rule is _bsn and whole:
        spellings = _bsn_spellings(value)
        if spellings is not None:
            return spellings
    if rule is _date:
        spellings = _date_spellings(value)
        if spellings is not None:
            return f"(?:{spellings})"
    return f"(?i:{_words(value)})" if rule is _casefold else _words(value)


def _edges(value: str) -> tuple[str, str]:
    """Whole-word guards. Only where the value itself begins or ends in a word
    character: an edge like the hyphen of ``16-12-`` is a boundary already, and
    the character beyond it can belong to another token's value."""
    value = value.strip()
    return (r"(?<!\w)" if re.match(r"\w", value[0]) else "",
            r"(?!\w)" if re.match(r"\w", value[-1]) else "")


def locate_pattern(token: str, value: str, inner: dict[str, str]) -> Located | None:
    """The pattern for ``value``, or None when nothing can be looked for: an
    empty value, a token inside it whose own value is not in ``inner`` (or has a
    token inside it again), or a value whose length changes when its case is
    folded. The caller treats None as not located."""
    if not value.strip():
        return None
    label = label_of(token)
    folds = _ignores_case(label)
    if folds and _fold_changes_length(value):
        return None
    whole = _PSEUDONYM_RE.search(value) is None
    parts, groups, pos = [], {}, 0
    expanded = value
    for m in _PSEUDONYM_RE.finditer(value):
        clear = inner.get(m.group(0), "")
        if not clear.strip() or _PSEUDONYM_RE.search(clear):
            return None
        if _ignores_case(label_of(m.group(0))):
            if _fold_changes_length(clear):
                return None
            folds = True
        if value[pos:m.start()].strip():
            parts.append(_body(label, value[pos:m.start()], whole))
        name = f"t{len(groups)}"
        groups[name] = m.group(0)
        parts.append(f"(?P<{name}>{_body(label_of(m.group(0)), clear)})")
        expanded = expanded.replace(m.group(0), clear)
        pos = m.end()
    if value[pos:].strip():
        parts.append(_body(label, value[pos:], whole))
    before, after = _edges(expanded)
    return Located(re.compile(before + r"\s*".join(parts) + after), groups, folds)
