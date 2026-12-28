# SPDX-License-Identifier: MIT
"""Is a public name, in this document, also a person's data? (public-names-are-not-pii)

Replacement is by value, so a value is readable everywhere in a document or
nowhere. Three tiers, because the risk differs:

- **Towns** (woonplaatsen, municipalities): many are surnames too (`Hoorn`,
  `Dongen`, `Vries`). Readable only when EVERY occurrence stands in a context
  from a closed list known to be about a place (`in Hoorn`, `gemeente Hoorn`,
  `burgemeester van Hoorn`, a column or table of towns, a PO-box line, a list
  `Huizen, Laren en Blaricum`). Anything else keeps the value masked: an
  unknown context errs towards protection, not towards reading.
- **Regions** (provinces, countries, safety regions): rarely a surname.
  Readable unless an occurrence stands where a surname does.
- **Bodies** of one word: as regions, but `De IND` is prose.

Vetoes for all: a word of a detected person's name; the place of a home
address; a title or initials before it; surname first after it; a hyphenated
name. Occurrences are found case-insensitively, so `DHR. HOORN` vetoes `Hoorn`.
"""
from __future__ import annotations

import re

_Q = "['\u2018\u2019]"
_H = "[-\u2010\u2011\u2013]"
_TITLES = "heer|hr|mevrouw|mevr|mvr|dhr|mw|mr|dr|drs|ir|ing|prof|fam|familie|wed".split("|")
# Lower case or capitalised, dot optional; in capitals only with a dot (`MW` is
# a megawatt, `DHR.` a title).
_TITLE = ("(?:(?:" + "|".join(_TITLES + [t.capitalize() for t in _TITLES]) + r")\.?"
          "|(?:" + "|".join(t.upper() for t in _TITLES) + r")\.)")
_INITIALS = r"(?:[A-Z][a-z]{0,3}\.[ \t]?){1,4}"
_PARTICLE = (r"(?i:van der|van den|van de|van " + _Q + r"t|van het|van|de|den|der|ter|ten"
             r"|te|op de|op den|op " + _Q + r"t|in " + _Q + r"t|uit de|uit den|v\.d\.|v/d)")
_W = r"[A-ZÀ-Ý][\wà-ÿ'-]+"
_STREET = (r"(?i:straat|laan|weg|plein|kade|gracht|dijk|singel|dreef|steeg|boulevard"
           r"|hof|pad|markt|park|brink|plantsoen|wal|baan|erf|veld|dam|poort|werf)")
_HOUSE_NR = r"(?:nr\.?\s*)?\d{1,5}(?:[ /" + _H[1:-1] + r"]?(?:app\.\s*)?[\w.]{1,6}){0,2}"
_MONTH = (r"(?i:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober"
          r"|november|december|jan|feb|mrt|apr|jun|jul|aug|sep|okt|nov|dec)")


def _ends(p: str) -> re.Pattern[str]:
    return re.compile("(?:" + p + r")\Z")          # \Z: `$` also matches before "\n"


# --- vetoes ------------------------------------------------------------------
_CONNECT = r"[ \t]*(?:,[ \t]*|[ \t](?i:te|in)[ \t]+)"
_HOUSEHOLD = _ends(r"\[POSTCODE:[0-9a-f]{8}\][\s,()]*(?:(?i:te|in)\s+)?"
                   r"|\b\w*" + _STREET + r"\s+" + _HOUSE_NR + r"[\s,()]*(?:(?i:te|in)\s+)?"
                   r"|\b[A-ZÀ-Ý][\wà-ÿ-]+\s+\d{1,5}\w{0,6}" + _CONNECT)
_ADDRESS_AFTER = re.compile(r"^[ \t]*,[ \t]*(?!(?i:postbus))[A-ZÀ-Ý][\wà-ÿ .'-]{1,40}\s\d{1,5}\b")
_TITLE_BEFORE = _ends(r"(?:(?<!\w)" + _TITLE + "|(?<![\\w.])" + _INITIALS
                      + r"|(?<![\w.])[A-Z](?=\s+" + _PARTICLE + r"\s))\s*(?:" + _PARTICLE
                      + r"\s+)?")
_SURNAME_FIRST = re.compile(r"^\s*,\s*(?:" + _TITLE + r"\s*)?(?:" + _INITIALS + r"(?:\s*"
                            + _PARTICLE + r")?|[A-Z]\s+" + _PARTICLE + "|" + _W + r"\s+"
                            + _PARTICLE + "|" + _PARTICLE + r")(?!\w)")
_NAME_PARTICLE = _ends(r"(?<!\w)(?P<w>" + _W + r")(?:\s+|" + _H + ")" + _PARTICLE + r"\s+")
# --- regions and bodies: a surname position ------------------------------------
_CAPITAL_PARTICLE = _ends(r"(?<![\w'])(?:Van|VAN|De|DE|Den|DEN|Der|DER|Ter|TER|Ten|TEN|Te|TE)"
                          r"(?:\s+(?i:der|den|de|het|" + _Q + r"t))?\s+")
_SHORT_PARTICLE = _ends(r"(?<!\w)(?:de|den|der|ter|ten|te)\s+")
_HYPHEN_BEFORE = _ends(r"[\wà-ÿ]" + _H)
# --- towns: closed lists of place contexts --------------------------------------
_PLACE_WORDS = (r"in|uit|nabij|rond|rondom|richting|vanuit|binnen|buiten|provincie"
                r"|provincies|gemeente|gemeenten|regio|stad|dorp|kern|hoofdstad"
                r"|veiligheidsregio|waterschap|station|kernen|dorpen|plaatsen")
_SAFE_WORD = _ends(r"(?:^|[\s(\"])(?:" + _PLACE_WORDS + "|" + "|".join(
    w.capitalize() for w in _PLACE_WORDS.split("|")) + r")\s+")
_TE = _ends(r"(?:^|\s)(?P<w>[a-zà-ÿ][\wà-ÿ-]*)\s+te\s+")      # `gevestigd te Utrecht`
_VAN_NOUNS = (r"burgemeester|wethouder|wethouders|college|raad|gemeenteraad|gemeente"
              r"|gemeenten|provincie|inwoners|bewoners|centrum|regio|stad|haven|station"
              r"|noorden|zuiden|oosten|westen|omgeving|buurt|hart|aandeel|verdeling|deel"
              r"|griffie|griffier|gemeentesecretaris|bestuur|grondgebied|inwonertal"
              r"|taakstelling|binnenstad|kern|dorp|wijken|wijk|gemeentehuis|stadhuis"
              r"|staten|rekenkamer|universiteit|hogeschool|politie|archief|havens")
_NOUNS = set(_VAN_NOUNS.split("|"))
_VAN_AFTER_NOUN = _ends(r"(?:^|\s)(?i:" + _VAN_NOUNS + r")\s+van\s+")
_PO_BOX_POSTCODE = _ends(r"\b[1-9]\d{3}\s?[A-Z]{2}\s+")
_NUMBER_TAIL = re.compile(r"^[ \t]+[\d.,%]+(?:[ \t].*)?$")
_DATELINE = re.compile(r"^,[ \t]*\d{1,2}[ \t]+" + _MONTH + r"\b")
_LIST_SEP = re.compile(r"(?:[ \t]*,[ \t]*|[ \t]+(?:en|of)[ \t]+)\Z")


def personal_somewhere(text: str, value: str, persons=(), addresses=(), *,
                       tier: str, is_place=lambda words: False) -> bool:
    """True when `value` must stay masked in this document. `tier`: "town",
    "region" or "body". `is_place(words)`: is this text a town or a region."""
    core = value.strip(" .,;:()\"")
    if not core:
        return True
    word = re.compile(r"(?<!\w)" + re.escape(core) + r"(?!\w)", re.IGNORECASE)
    if any(word.search(p) for p in persons):
        return True
    hits = list(word.finditer(text))
    if not hits:
        return True
    return any(_vetoed(text, m, addresses, is_place)
               or (tier == "town" and not _safe(text, m.start(), m.end(), is_place))
               or (tier == "town" and _named(text[max(0, m.start() - 80):m.start()], is_place))
               or (tier != "town" and _surname(text, m, tier, is_place)) for m in hits)


def _vetoed(text: str, m: re.Match, addresses, is_place) -> bool:
    before, after = text[max(0, m.start() - 80):m.start()], text[m.end():m.end() + 60]
    h = _HOUSEHOLD.search(before)
    # `Amsterdam 850` on the line above is a table row, not a street.
    if h and not ("\n" in h.group(0) and is_place(h.group(0).split()[0])):
        return True
    return bool(_TITLE_BEFORE.search(before) or _SURNAME_FIRST.match(after)
                or re.match(_H + r"\w", after) or _ADDRESS_AFTER.match(after)
                or any(re.search(re.escape(a) + r"[\s,()\-]*(?:(?i:te|in)\s+)?\Z", before)
                       for a in addresses if a))


def _surname(text: str, m: re.Match, tier: str, is_place) -> bool:
    """Regions: a surname position. Bodies (no surname-shaped one-word body is
    in the list, see the build): only a hyphen, as `De IND` is prose."""
    before = text[max(0, m.start() - 80):m.start()]
    if tier == "body":
        return bool(_HYPHEN_BEFORE.search(before))
    return bool(_CAPITAL_PARTICLE.search(before) or _SHORT_PARTICLE.search(before)
                or _HYPHEN_BEFORE.search(before) or _named(before, is_place))


def _named(before: str, is_place) -> bool:
    """`Jan van Haarlem`, `Jan te Winkel`: a particle after a name."""
    n = _NAME_PARTICLE.search(before)
    return bool(n and not is_place(n.group("w")) and n.group("w").casefold() not in _NOUNS)


def _safe(text: str, start: int, end: int, is_place, depth: int = 0) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    head = text[line_start:start]
    tail = text[end:len(text) if line_end < 0 else line_end]
    if not head.strip():
        if _DATELINE.match(tail):
            return True                                      # `Bussum, 12 mei 2022`
        if not tail.strip():                                 # a column of towns
            return _column(text, line_start, is_place, need=2)
        if _NUMBER_TAIL.match(tail):                         # a table: `Huizen 120`
            return _column(text, line_start, is_place, need=1)
    if _SAFE_WORD.search(head) or _PO_BOX_POSTCODE.search(head) or _VAN_AFTER_NOUN.search(head):
        return True
    te = _TE.search(head)
    if te and te.group("w").casefold() not in ("mevrouw", "heer", "familie"):
        return True
    sep = _LIST_SEP.search(head)
    if sep and depth < 6 and "," in head:      # a list of places has a comma
        words = head[:sep.start()].split()
        for n in range(1, min(4, len(words)) + 1):
            item = " ".join(words[-n:])
            prev = text.rfind(item, line_start, start)
            if item[:1].isupper() and is_place(item) and prev >= 0:
                return _safe(text, prev, prev + len(item), is_place, depth + 1)
    return False


def _column(text: str, line_start: int, is_place, need: int) -> bool:
    """`need` of the four nearest non-empty lines also start with a town or
    region: a column or table of places, not a signature."""
    near: list[str] = []
    end = line_start - 1                     # walk up: the two lines above
    while end > 0 and len(near) < 2:
        begin = text.rfind("\n", 0, end) + 1
        if text[begin:end].strip():
            near.append(text[begin:end])
        end = begin - 1
    begin = text.find("\n", line_start)      # walk down: the two lines below
    below = 0
    while begin >= 0 and below < 2:
        stop = text.find("\n", begin + 1)
        ln = text[begin + 1:len(text) if stop < 0 else stop]
        if ln.strip():
            near.append(ln)
            below += 1
        begin = stop

    def first(ln: str) -> str:
        return re.split(r"[ \t]+[\d.,%]", ln.strip(), maxsplit=1)[0].strip()
    return sum(1 for ln in near if first(ln) and is_place(first(ln))) >= need
