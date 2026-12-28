# SPDX-License-Identifier: MIT
"""Is a public name, in this document, also a person's data? (public-names-are-not-pii)

Replacement is by value, so a value is readable everywhere in a document or
nowhere. Two tiers, because the risk differs:

- **Towns** (woonplaatsen, municipalities): many are surnames too (`Hoorn`,
  `Dongen`, `Vries`). Readable only when EVERY occurrence stands in a context
  that is known to be about a place (`in Hoorn`, `gemeente Hoorn`, a table row,
  a PO-box line, a list of places). Anything else keeps the value masked:
  an unknown context errs towards protection, not towards reading.
- **Regions** (provinces, countries, safety regions) and one-word bodies:
  rarely a surname. Readable unless an occurrence stands where a surname does.

Vetoes for both: a word of a detected person's name; the place of a home
address; a title or initials before it; surname first after it.
"""
from __future__ import annotations

import re

_Q = "['\u2018\u2019]"                                   # apostrophes
_H = "[-\u2010\u2011\u2013]"                             # hyphens
_TITLE = r"(?i:heer|mevrouw|mevr|dhr|mw|mr|dr|drs|ir|ing|prof|fam|familie|wed)\.?"
_INITIALS = r"(?:[A-Z][a-z]?\.[ \t]?){1,4}"
_PARTICLE = (r"(?i:van der|van den|van de|van " + _Q + "t|van het|van|de|den|der|ter|ten|te"
             r"|op de|op den|op " + _Q + "t|in " + _Q + "t|uit de|uit den|v\\.d\\.|v/d)")
_W = r"[A-ZÀ-Ý][\wà-ÿ'-]+"
_STREET = (r"(?i:straat|laan|weg|plein|kade|gracht|dijk|singel|dreef|steeg|boulevard"
           r"|hof|pad|markt|park|brink|plantsoen|wal|baan|erf|veld|dam|poort|werf)")
_HOUSE_NR = r"(?:nr\.?\s*)?\d{1,5}(?:\s?[a-zA-Z]{1,4}\b|" + _H + r"[\dA-Za-z]{1,4})*"


def _ends(p: str) -> re.Pattern[str]:
    return re.compile("(?:" + p + r")\Z")      # \Z: `$` also matches before a final "\n"


# --- vetoes: this occurrence is a person's data ------------------------------
_HOUSEHOLD = _ends(r"(?:\[POSTCODE:[0-9a-f]{8}\]|\b(?P<street>\w*" + _STREET + r")\s+" + _HOUSE_NR
                   + r")[\s,()" + _H[1:-1] + r"]*(?:(?i:te|in)\s+)?")
_TITLE_BEFORE = _ends(r"(?:(?<!\w)" + _TITLE + "|(?<![\\w.])" + _INITIALS
                      + r")[ \t]*(?:" + _PARTICLE + r"\s+)?")
# Surname first: `Vries, H. de`, `Dongen, Jan van`, `Vries, mw. H.` (not
# `Utrecht, Postbus 1` or `Utrecht, Sharon Dijksma`).
_SURNAME_FIRST = re.compile(r"^\s*,\s*(?:" + _TITLE + r"\s*)?(?:" + _INITIALS + r"(?:\s*"
                            + _PARTICLE + ")?|" + _W + r"\s+" + _PARTICLE + "|" + _PARTICLE
                            + r")(?!\w)")
# --- region tier: a surname position ------------------------------------------
_CAPITAL_PARTICLE = _ends(r"(?<![\w'])(?:Van|VAN|De|DE|Den|DEN|Der|DER|Ter|TER|Ten|TEN|Te|TE)"
                          r"(?:\s+(?i:der|den|de|het|" + _Q + r"t))?\s+")
_SHORT_PARTICLE = _ends(r"(?<!\w)(?:de|den|der|ter|ten)\s+")
_NAME_PARTICLE = _ends(r"(?<!\w)(?P<w>" + _W + r")(?:\s+|" + _H + ")" + _PARTICLE + r"\s+")
_HYPHEN_BEFORE = _ends(r"[\wà-ÿ]" + _H)
# --- town tier: contexts known to be about a place ----------------------------
_PLACE_WORDS = (r"in|te|naar|uit|nabij|rond|rondom|richting|tussen|vanuit|binnen|buiten"
                r"|via|tot|provincie|provincies|gemeente|gemeenten|regio|stad|dorp|kern"
                r"|plaats|woonplaats|hoofdstad|veiligheidsregio|waterschap|station")
_SAFE_WORD = _ends(r"(?:^|[\s(\"])(?:" + _PLACE_WORDS + "|" + "|".join(
    w.capitalize() for w in _PLACE_WORDS.split("|")) + r")\s+")
_VAN_AFTER_NOUN = _ends(r"(?:^|\s)(?P<w>[a-zà-ÿ][\wà-ÿ-]*|[A-Z][a-zà-ÿ]+)\s+van\s+")
_PO_BOX_POSTCODE = _ends(r"\b[1-9]\d{3}\s?[A-Z]{2}\s+")
_ENUMERATION = re.compile(r"(?:\s*,\s*|\s+en\s+|\s+of\s+|\s*/\s*|\s*&\s*)\Z")
_NUMBER_TAIL = re.compile(r"^(?:[ \t]+[\d.,%]|,[ \t]*\d)")     # `Huizen 120`, `Bussum, 12 mei`
_NUMBER_LINE = re.compile(r"^[\s\d.,%]+$")
NOT_A_NAME = {w.casefold() for w in (
    "Gemeente", "Provincie", "Burgemeester", "Wethouder", "College", "Raad",
    "Gemeenteraad", "Inwoners", "Bewoners", "Centrum", "Stad", "Regio", "Haven",
    "Station", "Universiteit", "Hogeschool", "Ministerie", "Rechtbank", "Koning",
    "Koningin", "Commissaris", "Staten", "Kamer", "Noorden", "Zuiden", "Oosten",
    "Westen", "Omgeving", "Hart", "Kaart", "Brief", "Besluit", "Namens", "Aandeel",
    "Verdeling", "Uitvoering", "Bestuur", "Griffier", "Secretaris", "Voorzitter",
    "Directeur", "Beleid", "Opvang", "Inwonertal", "Taakstelling")}
_TITLE_WORDS = re.compile(r"^" + _TITLE + "$")


def personal_somewhere(text: str, value: str, persons=(), addresses=(), *,
                       tier: str, is_public=lambda words: False) -> bool:
    """True when `value` must stay masked in this document. `tier`: "town"
    (whitelist), "region" (surname positions) or "body" (vetoes only).
    `is_public(words)`: is this text a public name (a list of places)."""
    core = value.strip(" .,;:()\"")
    if not core:
        return True
    word = re.compile(r"(?<!\w)" + re.escape(core) + r"(?!\w)", re.IGNORECASE)
    if any(word.search(p) for p in persons if p.strip() != value):
        return True
    hits = list(re.finditer(r"(?<!\w)" + re.escape(core) + r"(?!\w)", text))
    if not hits:
        return True
    return any(_vetoed(text, m, addresses, is_public)
               or (tier == "town" and not _safe(text, m, is_public))
               or (tier == "region" and _surname(text, m)) for m in hits)


def _vetoed(text: str, m: re.Match, addresses, is_public) -> bool:
    before, after = text[max(0, m.start() - 80):m.start()], text[m.end():m.end() + 40]
    h = _HOUSEHOLD.search(before)        # `Amsterdam 850` is a table row, no street
    if h and not (h.group("street") and is_public(h.group("street"))):
        return True
    return bool(_TITLE_BEFORE.search(before)
                or _SURNAME_FIRST.match(after) or re.match(_H + r"\w", after)
                or any(re.search(re.escape(a) + r"[\s,()\-]*(?:(?i:te|in)\s+)?\Z", before)
                       for a in addresses if a))


def _surname(text: str, m: re.Match) -> bool:
    before = text[max(0, m.start() - 80):m.start()]
    if _CAPITAL_PARTICLE.search(before) or _SHORT_PARTICLE.search(before):
        return True
    if _HYPHEN_BEFORE.search(before):
        return True
    n = _NAME_PARTICLE.search(before)
    return bool(n and n.group("w").casefold() not in NOT_A_NAME)


def _safe(text: str, m: re.Match, is_public) -> bool:
    line_start = text.rfind("\n", 0, m.start()) + 1
    line_end = text.find("\n", m.end())
    head = text[line_start:m.start()]
    tail = text[m.end():len(text) if line_end < 0 else line_end]
    if not head.strip() and _NUMBER_TAIL.match(tail):
        return True                                   # a table row, a dateline
    if not head.strip() and not tail.strip():         # alone on its line: a column
        lines = [ln.strip() for ln in text.splitlines()]
        i = text.count("\n", 0, m.start())
        near = [next((ln for ln in reversed(lines[:i]) if ln), ""),
                next((ln for ln in lines[i + 1:] if ln), "")]
        return any(ln and (_NUMBER_LINE.match(ln) or is_public(ln)) for ln in near)
    if _SAFE_WORD.search(head) or _PO_BOX_POSTCODE.search(head):
        return True
    v = _VAN_AFTER_NOUN.search(head)
    if v and not _TITLE_WORDS.match(v.group("w")) and (
            v.group("w")[0].islower() or v.group("w").casefold() in NOT_A_NAME):
        return True
    sep = _ENUMERATION.search(head)
    if sep:
        words = head[:sep.start()].split()
        return any(is_public(" ".join(words[-n:])) for n in range(1, min(5, len(words)) + 1))
    return False
