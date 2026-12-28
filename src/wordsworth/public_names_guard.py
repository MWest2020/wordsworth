# SPDX-License-Identifier: MIT
"""Does a public name stand where a person's data stands? (public-names-are-not-pii)

`public_names.py` decides whether a value IS a place or body; this module
decides whether, in a given document, it is also part of a person's name or
home address. One such occurrence is enough: replacement is by value, so the
value is then masked everywhere in that document. Every rule errs towards
masking: a miss here leaves a surname readable, an extra hit only masks a
village as before.
"""
from __future__ import annotations

import re

# Lower-case particles as they stand between a first name (or initial, title)
# and a surname. `te` is not one: `gevestigd te Utrecht` is prose.
_PARTICLE = (r"(?:van der|van den|van de|van 't|van het|van|de|den|der|ter|ten"
             r"|op de|op den|op 't|in 't|uit de|uit den)")
_VAN = r"(?:van der|van den|van de|van 't|van het|van)"
# A particle written as part of a surname: capitalised or in capitals
# (`Van Dongen`, `De Vries`, `DE VRIES`, `Te Velde`).
_CAPS = (r"(?:Van der|Van den|Van de|Van 't|Van het|Van|De|Den|Der|Ter|Ten|Te"
         r"|VAN DER|VAN DEN|VAN DE|VAN|DE|DEN|DER|TER|TEN|TE|Op de|Op den|In 't)")
_SHORT = r"(?:de|den|der|ter|ten)"
_TITLE = r"(?i:heer|mevrouw|mevr|dhr|mw|mr|dr|drs|ir|ing|prof|fam|familie)\.?"
_INITIALS = r"(?:[A-Z][a-z]?\.[ \t]?){1,4}"
_W = r"[A-ZÀ-Ý][\wà-ÿ'-]+"
_GAP = r"\s+"          # also a line break: `Hendrik de\nVries`
_SEP = r"(?:\s+|-)"    # `Jansen-van Dongen`

# Capitalised words that may stand before `van <place>` without being a name.
NOT_A_NAME = {w.casefold() for w in (
    "Gemeente", "Provincie", "Burgemeester", "Wethouder", "College", "Raad",
    "Gemeenteraad", "Inwoners", "Bewoners", "Centrum", "Stad", "Regio", "Haven",
    "Station", "Universiteit", "Hogeschool", "Ministerie", "Rechtbank", "Koning",
    "Koningin", "Commissaris", "Staten", "Kamer", "Noorden", "Zuiden", "Oosten",
    "Westen", "Omgeving", "Hart", "Kaart", "Brief", "Besluit", "Namens",
    "Uitvoering", "Bestuur", "Griffier", "Secretaris", "Voorzitter", "Directeur")}


def _ends(p: str) -> re.Pattern[str]:
    return re.compile("(?:" + p + r")$")


_TITLE_OR_INITIAL = _ends(r"(?:(?<!\w)" + _TITLE + "|(?<!\\w)" + _INITIALS + ")"
                          + r"[ \t]*" + _GAP.replace("+", "*"))
_CAPITAL_PARTICLE = _ends(r"(?<![\w'])" + _CAPS + _GAP)
_SHORT_PARTICLE = _ends(r"(?<!\w)" + _SHORT + _GAP)
_HYPHENATED = _ends(r"[\wà-ÿ]-")
_TITLE_PARTICLE = _ends(r"(?:(?<!\w)" + _TITLE + "|(?<!\\w)" + _INITIALS + ")"
                        + r"\s*" + _PARTICLE + _GAP)
_NAME_PARTICLE = _ends(r"(?<!\w)(?P<w>" + _W + ")" + _SEP + _PARTICLE + _GAP)
_NAME_VAN = _ends(r"(?<!\w)(?P<w>" + _W + ")" + _SEP + _VAN + _GAP)
_STREET = (r"(?i:straat|laan|weg|plein|kade|gracht|dijk|singel|dreef|steeg|boulevard"
           r"|hof|pad|markt|park|brink|plantsoen|wal|baan|erf|veld|dam|poort|werf"
           r"|haven|straatweg|dreef|weide|akker|hoek|zijde)")
_HOUSE_NR = r"\d{1,5}(?:[ -]?[a-zA-Z]{1,3}\b|-\d{1,4}|-[IVX]{1,4}| bis)?"
_HOUSEHOLD = _ends(r"(?:\[POSTCODE:[0-9a-f]{8}\]|" + _STREET + r"[ \t]+" + _HOUSE_NR
                   + r")[\s,]*")
# Surname first: `Vries, H. de`, `Dongen, Jan van`.
_SURNAME_FIRST = re.compile(r"^,[ \t]*(?:" + _INITIALS + "|" + _W + r"[ \t]+" + _PARTICLE
                            + r"(?!\w))")


def personal_somewhere(text: str, value: str, persons=(), addresses=(), *,
                       body: bool = False) -> bool:
    """Does `value` stand anywhere in `text` where a person's data stands?

    `persons`: PERSON values of this document; a value that is a word of one
    of them (`Elst` in `Sanne Elst`) is part of a name, wherever it stands.
    `addresses`: address values of this document. `body`: a one-word body,
    where a lower-case `de`/`het` before it is prose (`de IND`)."""
    core = value.strip(" .,;:()\"'")
    if not core:
        return True
    word = re.compile(r"(?<!\w)" + re.escape(core) + r"(?!\w)", re.IGNORECASE)
    if any(word.search(p) for p in persons if p.strip() != value):
        return True
    return any(_at(text, m.start(), m.end(), persons, addresses, body)
               for m in word.finditer(text))


def _at(text: str, start: int, end: int, persons, addresses, body: bool) -> bool:
    before, after = text[max(0, start - 80):start], text[end:end + 40]
    if (_HOUSEHOLD.search(before) or _CAPITAL_PARTICLE.search(before)
            or _TITLE_OR_INITIAL.search(before) or _HYPHENATED.search(before)
            or _TITLE_PARTICLE.search(before) or _SURNAME_FIRST.match(after)):
        return True
    if not body and _SHORT_PARTICLE.search(before):
        return True
    m = (_NAME_VAN if body else _NAME_PARTICLE).search(before)
    if m and m.group("w").casefold() not in NOT_A_NAME:
        return True
    return any(re.search(re.escape(v) + r"(?:" + _SEP + _PARTICLE + r")?[\s,-]*$", before)
               for v in (*persons, *addresses) if v)
