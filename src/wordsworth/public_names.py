# SPDX-License-Identifier: MIT
"""Public names are not personal data (change public-names-are-not-pii).

Mark, 2026-12-28: "namen provincies, steden en overheden zijn nooit PII, het
zijn geen personen." A detection of type LOCATION or ORGANIZATION whose whole
value is a place (province, municipality, woonplaats, country) or a government
body from `lists/public-names.json` is dropped before replacement, so the name
stays readable. Nothing else changes: PERSON, ADDRESS and every other type are
never looked at, and a value that is only partly a public name stays masked.

Three guards keep a person's data masked where a place name is part of it:

- **Name position.** Many Dutch surnames are place names (`de Vries`, `van
  Dongen`). A value that anywhere in the text stands where a surname stands --
  after a particle that follows a name, an initial or a title; after a
  capitalised particle; directly after a detected person -- is not dropped.
  Replacement is by value, so it is then masked everywhere in that document:
  the safe side.
- **Home address.** A place directly after a household postcode (already a
  token here; a PO box keeps its postcode readable) or after a street with a
  house number is part of a person's address and is not dropped.
- **Roles.** A PERSON detection that is only a role and a public name
  (`de burgemeester van Utrecht`) is not a person's name and is dropped; a span
  that also holds a name does not fullmatch and stays masked.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

FILE = "public-names.json"
LAYER = "public_name"
#: Detection types a public name may be exempted from. Never PERSON, ADDRESS.
TYPES = frozenset({"LOCATION", "LOCATIE", "ORGANIZATION", "ORGANISATIE"})
_PLACE_KEYS = ("provincies", "gemeenten", "woonplaatsen", "landen")

# A body word before a place names the body of that place (`gemeente Utrecht`).
_PREFIXES = ("college van burgemeester en wethouders van", "college van b&w van",
             "college van b en w van", "provinciale staten van",
             "gedeputeerde staten van", "gemeenteraad van", "raad van",
             "gemeente", "provincie", "waterschap", "hoogheemraadschap",
             "veiligheidsregio", "regio", "stad", "rechtbank", "gerechtshof")
_ARTICLE = re.compile(r"^(?:de|het|'t)\s+")
_ROLES = ("burgemeester", "loco-burgemeester", "wethouder", "wethouders",
          "gemeentesecretaris", "griffier", "commissaris van de koning",
          "commissaris van de koningin", "gedeputeerde", "minister",
          "staatssecretaris", "voorzitter", "directeur", "secretaris",
          "dijkgraaf", "gouverneur", "ambassadeur", "consul", "ombudsman")
_ROLE_RE = re.compile(r"^(?:de |het )?(?:" + "|".join(map(re.escape, _ROLES))
                      + r")(?: (?:van|der|voor)(?: de| het)?)? (?P<rest>.+)$")

_PARTICLE = r"(?:van der|van den|van de|van|de|den|der|ter|ten)"
# Capitalised words that may stand before "van <place>" without being a name.
_NOT_A_NAME = {w.casefold() for w in (
    "Gemeente", "Provincie", "Burgemeester", "Wethouder", "College", "Raad",
    "Gemeenteraad", "Inwoners", "Bewoners", "Centrum", "Stad", "Regio", "Haven",
    "Station", "Universiteit", "Hogeschool", "Ministerie", "Rechtbank", "Koning",
    "Koningin", "Commissaris", "Staten", "Kamer", "Noorden", "Zuiden", "Oosten",
    "Westen", "Omgeving", "Hart", "Kaart", "Brief", "Besluit", "Namens",
    "Uitvoering", "Bestuur", "Griffier", "Secretaris", "Voorzitter", "Directeur")}


def _key(value: str) -> str:
    """Compare form: whitespace collapsed (OCR breaks lines inside a name),
    casefolded, hyphens and quotes unified, diacritics kept and folded both."""
    v = " ".join(value.replace("\u2019", "'").replace("\u2013", "-").split())
    v = v.strip(" .,;:()\"").casefold().replace("-", " ")
    return " ".join(v.split())


def _ascii(v: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", v)
                   if not unicodedata.combining(c))


@dataclass
class PublicNames:
    places: frozenset[str] = frozenset()
    bodies: frozenset[str] = frozenset()
    raw: bytes = b""

    @classmethod
    def load(cls, directory: str | Path | None) -> "PublicNames":
        """`public-names.json` in the lists directory; absent = no public names
        (everything is masked as before -- the safe side). A file without its
        provenance or with an empty section is a hard error."""
        if not directory or not (Path(directory) / FILE).exists():
            return cls()
        path = Path(directory) / FILE
        raw = path.read_bytes()
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("_herkomst", {}).get("sources"):
            raise ValueError(f"{path}: no _herkomst.sources; a list that cannot "
                             "say where it came from is not reviewable")
        for k in (*_PLACE_KEYS, "organen"):
            if not isinstance(data.get(k), list) or not data[k]:
                raise ValueError(f"{path}: section {k!r} missing or empty")
        places = {_key(x) for k in _PLACE_KEYS for x in data[k]}
        bodies = {_key(x) for x in data["organen"]}
        return cls(frozenset(places | {_ascii(p) for p in places}),
                   frozenset(bodies | {_ascii(b) for b in bodies}), raw)

    def __bool__(self) -> bool:
        return bool(self.places)

    def _known(self, k: str) -> str | None:
        """'place', 'body' or None for a compare-form value."""
        for v in (k, _ascii(k)):
            if v in self.places:
                return "place"
            if v in self.bodies:
                return "body"
        return None

    def kind(self, value: str) -> str | None:
        """'place' or 'body' when the WHOLE value is a public name, else None.
        A leading article is dropped only before a body (`de gemeente Utrecht`),
        never before a bare place: `de Vries` is a surname, `Vries` a village."""
        k = _key(value)
        found = self._known(k)
        if found:
            return found
        bare = _ARTICLE.sub("", k)
        if bare != k and self._known(bare) == "body":
            return "body"
        for p in _PREFIXES:
            if bare.startswith(p + " ") and self._known(bare[len(p) + 1:]):
                return "body"
        return None

    def is_role(self, value: str) -> bool:
        """`de burgemeester van Utrecht`: a role and a public name, no name."""
        m = _ROLE_RE.match(_key(value))
        return bool(m) and self.kind(m.group("rest")) is not None

    def filter(self, text: str, detections: list) -> tuple[list, dict[str, int]]:
        """(kept, dropped count per type). Pure: no value leaves this frame."""
        if not self:
            return list(detections), {}
        persons = {e.text.strip() for e in detections
                   if e.entity_type.upper() == "PERSON" and e.text and e.text.strip()}
        verdict: dict[str, bool] = {}
        kept, dropped = [], {}
        for e in detections:
            t = e.entity_type.upper()
            value = (e.text or "").strip()
            if t in TYPES and value:
                if value not in verdict:
                    kind = self.kind(value)
                    verdict[value] = kind == "body" or (
                        kind == "place" and not personal_somewhere(text, value, persons))
                public = verdict[value]
            else:
                public = t == "PERSON" and bool(value) and self.is_role(value)
            if public:
                dropped[t] = dropped.get(t, 0) + 1
            else:
                kept.append(e)
        return kept, dropped


_TITLE = r"(?i:heer|mevrouw|mevr|dhr|mw|mr|dr|drs|ir|ing|prof|fam|familie)\.?"
_INITIAL = r"(?<![\w.])[A-Z]\."
_NAME_BEFORE_PARTICLE = re.compile(
    r"(?:(?<!\w)(?P<w>[A-ZÀ-Ý][\wà-ÿ'-]+)|(?<!\w)" + _TITLE + "|" + _INITIAL + r")"
    r"[ \t]+(?i:" + _PARTICLE + r")[ \t]+$")
_TITLE_OR_INITIAL = re.compile(r"(?:(?<!\w)" + _TITLE + "|" + _INITIAL + r")[ \t]+$")
# A capitalised particle (`Van Dongen`, `De Vries`) is how Dutch writes a surname
# without a first name; a short particle (`de`, `ter`) never stands before a bare
# place name in prose. `van` in lower case does (`de burgemeester van Utrecht`).
_SURNAME_PARTICLE = re.compile(
    r"(?<!\w)(?:Van der|Van den|Van de|Van|De|Den|Der|Ter|Ten|de|den|der|ter|ten)"
    r"[ \t]+$")
_HOUSEHOLD = re.compile(r"(?:\[POSTCODE:[0-9a-f]{8}\]|(?:straat|laan|weg|plein|kade"
                        r"|gracht|dijk|singel|dreef|steeg|boulevard)[ \t]+\d{1,4}"
                        r"[a-zA-Z]?)[ \t]*,?[ \t]*$")


def personal_somewhere(text: str, value: str, persons=()) -> bool:
    """Does `value` stand, anywhere in `text`, where a person's data stands?
    One such occurrence is enough: replacement is by value, document-wide."""
    pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)")
    return any(_personal_at(text, m.start(), persons) for m in pattern.finditer(text))


def _personal_at(text: str, start: int, persons) -> bool:
    before = text[max(0, start - 80):start]
    if (_HOUSEHOLD.search(before) or _SURNAME_PARTICLE.search(before)
            or _TITLE_OR_INITIAL.search(before)):
        return True
    m = _NAME_BEFORE_PARTICLE.search(before)
    if m and (m.group("w") is None or m.group("w").casefold() not in _NOT_A_NAME):
        return True
    return any(re.search(re.escape(p) + r"(?:[ \t]+(?i:" + _PARTICLE + r"))?[ \t]*$",
                         before) for p in persons)
