# SPDX-License-Identifier: MIT
"""Is a public name, in this document, also a person's data? (public-names-are-not-pii)

A place (many are surnames: `Hoorn`, `Vries`, `Limburg`) is readable only when
EVERY occurrence stands in a context from a closed list known to be about a
place; anything else keeps it masked, document-wide. A one-word body is readable
unless hyphenated to a name. Vetoes: see `_vetoed`. Design: design.md.
"""
from __future__ import annotations

import bisect
import re

_Q = "['\u2018\u2019]"
_H = "[-\u2010\u2011\u2013]"
_TITLES = "heer|hr|mevrouw|mevr|mvr|dhr|mw|mr|dr|drs|ir|ing|prof|fam|familie|wed".split("|")
# In capitals only with a dot: `MW` is a megawatt, `DHR.` a title.
_TITLE = ("(?:(?:" + "|".join(_TITLES + [t.capitalize() for t in _TITLES]) + r")\.?"
          "|(?:" + "|".join(t.upper() for t in _TITLES) + r")\.)")
_INITIALS = r"(?:[A-Z][a-z]{0,3}\.[ \t]?){1,4}"
_PARTICLE = (r"(?i:van der|van den|van de|van " + _Q + r"t|van het|van|de|den|der|ter|ten"
             r"|te|op de|op den|op " + _Q + r"t|in " + _Q + r"t|uit de|uit den|v\.d\.|v/d)")
_W = r"[A-ZÀ-Ý][\wà-ÿ'-]+"
_STREET = (r"(?i:straat|laan|weg|plein|kade|gracht|dijk|singel|dreef|steeg|boulevard"
           r"|hof|pad|markt|park|brink|plantsoen|wal|baan|erf|veld|dam|poort|werf)")
_HOUSE_NR = r"(?:nr\.?\s*)?\d{1,5}(?:[ /" + _H[1:-1] + r"]?(?:app\.\s*)?[\w.]{1,6}){0,2}"
_MONTH = r"(?i:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december|jan|feb|mrt|apr|jun|jul|aug|sep|okt|nov|dec)"


def _ends(p: str) -> re.Pattern[str]:
    return re.compile("(?:" + p + r")\Z")          # \Z: `$` also matches before "\n"

# --- vetoes ------------------------------------------------------------------
_CONNECT = r"[ \t]*(?:,[ \t]*|[ \t](?i:te|in)[ \t]+)"
_SHORT_NR = r"\d{1,5}(?:[ " + _H[1:-1] + r"]?[A-Za-z]{1,3}\b| bis)?"
_HOUSEHOLD = _ends(r"\[POSTCODE:[0-9a-f]{8}\][\s,()]*(?:(?i:te|in)\s+)?"
                   r"|\b\w*" + _STREET + r"\s+" + _HOUSE_NR + r"[\s,()]*(?:(?i:te|in)\s+)?"
                   r"|\b[A-ZÀ-Ý][\wà-ÿ-]+\s+" + _SHORT_NR + _CONNECT)
_ADDRESS_AFTER = re.compile(r"^[ \t]*[,(]?[ \t]*(?:(?i:aan|op)(?: de| het)?[ \t]+)?"
                            r"(?!(?i:postbus))[A-ZÀ-Ý'][\wà-ÿ .'-]{1,40}\s\d{1,5}\b")
_TITLE_BEFORE = _ends(r"(?:(?<!\w)" + _TITLE + "|(?<![\\w.])" + _INITIALS
                      + r"|(?<![\w.])[A-Z](?=\s+" + _PARTICLE + r"\s))\s*(?:" + _PARTICLE
                      + r"\s+)?")
_SURNAME_FIRST = re.compile(r"^\s*,\s*(?:" + _TITLE + r"\s*)?(?:" + _INITIALS + r"(?:\s*"
                            + _PARTICLE + r")?|[A-Z]\s+" + _PARTICLE + "|" + _W + r"\s+"
                            + _PARTICLE + "|" + _PARTICLE + r")(?!\w)")
_NAME_PARTICLE = _ends(r"(?<!\w)(?P<w>" + _W + r")(?:\s+|" + _H + ")" + _PARTICLE + r"\s+")
_HYPHEN_BEFORE = _ends(r"[\wà-ÿ]" + _H)
# --- towns: closed lists of place contexts --------------------------------------
_PLACE_WORDS = (r"in|uit|nabij|rond|rondom|richting|vanuit|binnen|buiten|provincie"
                r"|provincies|gemeente|gemeenten|regio|stad|dorp|kern|hoofdstad"
                r"|veiligheidsregio|waterschap|station|kernen|dorpen|plaatsen")
_SAFE_WORD = _ends(r"(?:^|[\s(\"])(?:" + _PLACE_WORDS + "|" + "|".join(
    w.capitalize() for w in _PLACE_WORDS.split("|")) + r")\s+")
_TE = _ends(r"(?:^|\s)(?i:gevestigd|gevestigde|gelegen|gehouden|gehuisvest|wonende"
            r"|woonachtig|geboren|overleden|opgericht|ingeschreven|plaatsvinden)\s+te\s+")
_VAN_NOUNS = (r"burgemeester|college|raad|gemeenteraad|gemeente"
              r"|gemeenten|provincie|inwoners|bewoners|centrum|regio|stad|haven|station"
              r"|noorden|zuiden|oosten|westen|omgeving|buurt|hart|aandeel|verdeling|deel"
              r"|griffie|griffier|gemeentesecretaris|bestuur|grondgebied|inwonertal"
              r"|taakstelling|binnenstad|kern|dorp|wijken|wijk|gemeentehuis|stadhuis"
              r"|staten|rekenkamer|universiteit|hogeschool|politie|archief|havens")
_NOUNS = set(_VAN_NOUNS.split("|"))
_VAN_AFTER_NOUN = _ends(r"(?:^|[\s-])(?i:" + _VAN_NOUNS + r")\s+van\s+")
_PO_BOX_POSTCODE = _ends(r"\b[1-9]\d{3}\s?[A-Z]{2}\s+")
_NUMBER_TAIL = re.compile(r"^[ \t]+[\d.,%]+(?:[ \t].*)?$")
_DATELINE = re.compile(r"^,[ \t]*\d{1,2}[ \t]+" + _MONTH + r"\b")
_LIST_SEP = re.compile(r"(?:[ \t]*,[ \t]*|[ \t]+(?:en|of)[ \t]+)\Z")


def personal_somewhere(text: str, value: str, persons=(), addresses=None, *,
                       tier: str, is_place=lambda words: False, hits=None) -> bool:
    """True when `value` must stay masked. `tier`: "place" or "body";
    `addresses`: `addresses_pattern(...)`; `hits`: from `occurrences`."""
    core = value.strip(" .,;:()\"")
    if not core:
        return True
    word = re.compile(r"(?<!\w)" + re.escape(core) + r"(?!\w)", re.IGNORECASE)
    if any(word.search(p) for p in persons):
        return True
    hits = list(word.finditer(text)) if hits is None else hits
    if not hits:
        return True
    return any(_vetoed(text, m, addresses, is_place)
               or (tier == "place" and (_named(text[max(0, m.start() - 80):m.start()], is_place)
                                        or not _safe(text, m.start(), m.end(), is_place)))
               or (tier == "body" and _HYPHEN_BEFORE.search(text[max(0, m.start() - 2):m.start()]))
               for m in hits)


def addresses_pattern(text: str, values):
    """(sorted ends, sorted starts) of the address values, in one pass."""
    vs = sorted({v for v in values if v}, key=len, reverse=True)
    if not vs:
        return None
    spans = [m.span() for m in re.finditer("|".join(map(re.escape, vs)), text)]
    return sorted(e for _, e in spans), sorted(b for b, _ in spans)


def _near_address(text: str, m: re.Match, addresses) -> bool:
    ends, starts = addresses
    gap = r"[\s,()\-]*(?:(?i:te|in)\s+)?\Z"
    i = bisect.bisect_right(ends, m.start()) - 1      # the last address before
    if i >= 0 and m.start() - ends[i] <= 12 and re.match(gap, text[ends[i]:m.start()]):
        return True
    j = bisect.bisect_left(starts, m.end())           # the first address after
    return j < len(starts) and starts[j] - m.end() <= 60


def occurrences(text: str, values) -> dict[str, list[re.Match]]:
    """Whole-word, case-insensitive occurrences per value (casefolded), in one
    pass; a value inside a longer one (`Bergen`) gets a pass of its own."""
    cores = sorted({v.strip(" .,;:()\"") for v in values} - {""}, key=len, reverse=True)
    out: dict[str, list[re.Match]] = {c.casefold(): [] for c in cores}
    if not cores:
        return out
    alt = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, cores)) + r")(?!\w)", re.IGNORECASE)
    for m in alt.finditer(text):
        out.setdefault(m.group(0).casefold(), []).append(m)
    for c in cores:
        if any(c.casefold() in o.casefold() and c != o for o in cores):
            out[c.casefold()] = list(re.finditer(r"(?<!\w)" + re.escape(c) + r"(?!\w)",
                                                 text, re.IGNORECASE))
    return out


def _vetoed(text: str, m: re.Match, addresses, is_place) -> bool:
    """A home address, a title or initials before, surname first or a hyphen
    after, a split-particle surname (`In 't Veld`)."""
    before, after = text[max(0, m.start() - 80):m.start()], text[m.end():m.end() + 80]
    h = _HOUSEHOLD.search(before)
    if h and not ("\n" in h.group(0) and is_place(h.group(0).split()[0])):
        return True
    if addresses is not None and _near_address(text, m, addresses):
        return True
    if (re.match(r"(?:" + _Q + r"t|de|den|der|het|ter|ten)\s", m.group(0))
            and re.search(r"(?<!\w)(?i:in|uit|op)\s+\Z", before)):
        return True
    if re.search(r"\w[ \t]+(?:In|Uit|Op)[ \t]+\Z", before):     # `mevrouw In 't Veld`
        return True
    return bool(_TITLE_BEFORE.search(before) or _SURNAME_FIRST.match(after)
                or re.match(_H + r"\w", after) or _ADDRESS_AFTER.match(after))


def _named(before: str, is_place) -> bool:
    """`Jan van Haarlem`, `Jan te Winkel`: a particle after a name."""
    n = _NAME_PARTICLE.search(before)
    return bool(n and not is_place(n.group("w")) and n.group("w").casefold() not in _NOUNS)


def _safe(text: str, start: int, end: int, is_place, depth: int = 0) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    head = text[max(line_start, start - 120):start]           # bounded: long lines
    tail = text[end:min(end + 120, len(text) if line_end < 0 else line_end)]
    line_head_empty = start - line_start <= 120 and not head.strip()
    line_tail_empty = (line_end < 0 or line_end - end <= 120) and not tail.strip()
    if line_head_empty:
        if _DATELINE.match(tail):
            return True                                      # `Bussum, 12 mei 2022`
        if line_tail_empty or _NUMBER_TAIL.match(tail):     # a column or table of places
            return _column(text, line_start, is_place, need=2)
    if _SAFE_WORD.search(head) or _PO_BOX_POSTCODE.search(head) or _VAN_AFTER_NOUN.search(head):
        return True
    if _TE.search(head):
        return True
    sep = _LIST_SEP.search(head)
    if sep and depth < 6 and "," in head:      # a list of places has a comma
        words = head[:sep.start()].split()
        for n in range(1, min(4, len(words)) + 1):
            item = " ".join(words[-n:])
            prev = text.rfind(item, max(line_start, start - 120), start)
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
