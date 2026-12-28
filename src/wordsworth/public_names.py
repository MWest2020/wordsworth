# SPDX-License-Identifier: MIT
"""Public names are not personal data (change public-names-are-not-pii).

Mark, 2026-12-28: "namen provincies, steden en overheden zijn nooit PII, het
zijn geen personen." A detection of type LOCATION or ORGANIZATION whose whole
value is a place (province, municipality, woonplaats, country) or a government
body from `lists/public-names.json` is dropped before replacement, so the name
stays readable. Nothing else changes: PERSON, ADDRESS and every other type are
never exempted, a value that is only partly a public name stays masked, and a
deny-list detection is never dropped.

Guards (`public_names_guard.py`, design.md): a place, or a one-word body, that
anywhere stands where a surname or a home address stands is masked
document-wide (replacement is by value); a bare role with a public name
(`de burgemeester van Utrecht`) is no person's name.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .public_names_guard import personal_somewhere

FILE = "public-names.json"
LAYER = "public_name"
#: Detection types a public name may be exempted from. Never PERSON, ADDRESS.
TYPES = frozenset({"LOCATION", "LOCATIE", "ORGANIZATION", "ORGANISATIE"})
PERSON_TYPES = frozenset({"PERSON", "PERSOON"})
ADDRESS_TYPES = frozenset({"ADDRESS", "ADRES"})
_PLACE_KEYS = ("provincies", "gemeenten", "woonplaatsen", "landen")
_OPTIONAL_PLACE_KEYS = ("plaatsen_aanvulling", "regios")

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
# Matched on the value as written: the preposition must be there and in lower
# case (`burgemeester van Utrecht`), never optional (`burgemeester Hoorn` is a
# person) and never a capitalised particle (`directeur Van Dongen`).
_ROLE_RE = re.compile(
    r"^(?:[Dd]e |[Hh]et )?(?i:" + "|".join(re.escape(r.replace("-", " ")) for r in _ROLES)
    + r") (?:van|voor)(?: de| het)? (?P<rest>.+)$")
_PARTICLE_START = re.compile(r"^(?i:de|den|der|ter|ten|te|van|het|'t)\s")
_ABBREVIATION = re.compile(r"[A-Z][A-Z&+-]{1,7}")


def _key(value: str) -> str:
    """Compare form: whitespace collapsed (OCR breaks lines inside a name),
    soft hyphens dropped, dashes and quotes unified, casefolded."""
    v = value.replace("\u00ad", "")
    for a, b in (("\u2019", "'"), ("\u2018", "'"), ("\u2010", "-"), ("\u2011", "-"),
                 ("\u2013", "-")):
        v = v.replace(a, b)
    v = " ".join(v.split()).strip(" .,;:\"").casefold().replace("-", " ")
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
        places = {_key(x) for k in (*_PLACE_KEYS, *_OPTIONAL_PLACE_KEYS)
                  for x in data.get(k, [])}
        bodies = {_key(x) for x in data["organen"]}
        return cls(frozenset(places | {_ascii(p) for p in places}),
                   frozenset(bodies | {_ascii(b) for b in bodies}), raw)

    def __bool__(self) -> bool:
        return bool(self.places)

    def _known(self, k: str) -> str | None:
        """'place', 'body' or None for a compare-form value."""
        a = _ascii(k)
        return ("place" if {k, a} & self.places else
                "body" if {k, a} & self.bodies else None)

    def kind(self, value: str) -> str | None:
        """'place' or 'body' when the WHOLE value is a public name, else None.
        A leading article is dropped only before a body of several words or an
        abbreviation (`de gemeente Utrecht`, `het COA`), never before a bare
        place or a one-word name: `de Vries` is a surname, `Vries` a village."""
        k = _key(value)
        found = self._known(k)
        if found:
            return found
        bare = _ARTICLE.sub("", k)
        if bare != k and self._known(bare) == "body":
            written = re.sub(r"^(?i:de|het|'t)\s+", "", " ".join(value.split()))
            if " " in bare or _ABBREVIATION.fullmatch(written):
                return "body"
        for p in _PREFIXES:
            if bare.startswith(p + " ") and self._known(bare[len(p) + 1:]):
                return "body"
        return None

    def is_role(self, value: str) -> bool:
        """`de burgemeester van Utrecht`: a role and a public name, no name."""
        m = _ROLE_RE.match(" ".join(value.replace("-", " ").split()))
        if not m:
            return False
        rest = m.group("rest")
        kind = self.kind(rest)
        return kind == "body" or (kind == "place" and not _PARTICLE_START.match(rest))

    def filter(self, text: str, detections: list) -> tuple[list, dict[str, int]]:
        """(kept, dropped count per type). Pure: no value leaves this frame."""
        if not self:
            return list(detections), {}
        roles = {e.text.strip() for e in detections
                 if e.entity_type.upper() in PERSON_TYPES and e.text
                 and e.layer != "list" and self.is_role(e.text.strip())}
        persons = {e.text.strip() for e in detections
                   if e.entity_type.upper() in PERSON_TYPES and e.text
                   and e.text.strip() and e.text.strip() not in roles}
        addresses = {e.text.strip() for e in detections if e.text and (
            e.entity_type.upper() in ADDRESS_TYPES or e.layer == "list")}
        verdict: dict[str, bool] = {}
        kept, dropped = [], {}
        for e in detections:
            t = e.entity_type.upper()
            value = (e.text or "").strip()
            if e.layer == "list" or not value:
                public = False                 # a deny rule always wins
            elif t in PERSON_TYPES:
                public = value in roles
            elif t in TYPES:
                if value not in verdict:
                    kind = self.kind(value)
                    one_word = kind == "body" and " " not in _ARTICLE.sub("", _key(value))
                    verdict[value] = kind is not None and not (
                        (kind == "place" or one_word) and personal_somewhere(
                            text, value, persons, addresses, body=one_word))
                public = verdict[value]
            else:
                public = False
            if public:
                dropped[t] = dropped.get(t, 0) + 1
            else:
                kept.append(e)
        return kept, dropped
