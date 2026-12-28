# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: the name and address shapes that must keep a
place masked, found by the independent review of #660."""
from __future__ import annotations

import json
import re
import shutil

import pytest

from test_public_names import LIJSTEN, _run
from wordsworth.detection_lists import DetectionLists


def _gone(word: str, text: str) -> bool:
    return not re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.IGNORECASE)


@pytest.mark.parametrize("text, found, word", [
    # A role with a surname is a person: no preposition, or a capital particle.
    ("Gesproken met burgemeester Hoorn.", [("PERSON", "burgemeester Hoorn")], "Hoorn"),
    ("Gesproken met directeur Van Dongen.", [("PERSON", "directeur Van Dongen")], "Dongen"),
    ("Gesproken met voorzitter De Waal.", [("PERSON", "voorzitter De Waal")], "Waal"),
    # A full name found as one PERSON protects the lone surname elsewhere.
    ("Gesproken met Sanne Elst. Vervolgens meldde Elst bezwaar aan.",
     [("PERSON", "Sanne Elst"), ("LOCATION", "Elst")], "Elst"),
    ("Gesproken met Anna Stark. Stark tekende.",
     [("PERSON", "Anna Stark"), ("ORGANIZATION", "Stark")], "Stark"),
    ("Gesproken met Sanne Elst.", [("PERSOON", "Sanne Elst"), ("LOCATIE", "Elst")], "Elst"),
    # A place whose name starts with a particle is often a surname.
    ("Volgens De Waal is dat zo.", [("LOCATION", "De Waal")], "De Waal"),
    ("Brief aan Hendrik de Waal.", [("LOCATION", "de Waal")], "de Waal"),
    # Initials, capitals, double names, more particles, surname first, line breaks.
    ("Gesproken met J.P. Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Gesproken met J.P. van Dongen.", [("LOCATION", "Dongen")], "Dongen"),
    ("Gesproken met mevr. A.B. van Dongen.", [("LOCATION", "Dongen")], "Dongen"),
    ("Gesproken met Th. Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Betreft: DE VRIES", [("LOCATION", "VRIES")], "VRIES"),
    ("Aan: VAN DONGEN", [("LOCATION", "DONGEN")], "DONGEN"),
    ("Gesproken met mevrouw Jansen-Hoorn.", [("PERSON", "Jansen"), ("LOCATION", "Hoorn")], "Hoorn"),
    ("Gesproken met mevrouw Jansen-van Dongen.",
     [("PERSON", "Jansen"), ("LOCATION", "Dongen")], "Dongen"),
    ("Gesproken met Jan van 't Veen.", [("PERSON", "Jan"), ("LOCATION", "Veen")], "Veen"),
    ("Aanwezig: Vries, H. de", [("LOCATION", "Vries")], "Vries"),
    ("Aanwezig: Dongen, J. van", [("LOCATION", "Dongen")], "Dongen"),
    ("Brief aan Hendrik de\nVries.", [("LOCATION", "Vries")], "Vries"),
    ("Brief aan Hendrik de Vries.Hij zei", [("LOCATION", "Vries.")], "Vries"),
    # One-word bodies: capitals, after a title or initial with any particle.
    ("Gesproken met mevrouw STARK.", [("ORGANIZATION", "STARK")], "STARK"),
    ("Gesproken met mevrouw de Stark.", [("ORGANIZATION", "Stark")], "Stark"),
    ("Brief aan Jan de Rijk.", [("ORGANIZATION", "de Rijk")], "Rijk"),
    ("Brief aan Jan de Rijk.", [("ORGANIZATION", "Rijk")], "Rijk"),
])
def test_a_place_in_a_name_stays_masked(text, found, word):
    r = _run(text, *found)
    assert _gone(word, r.text), r.text


@pytest.mark.parametrize("text, found", [
    ("Bewoner van Kerkstraat 12, Utrecht ontving de brief.", [("LOCATION", "Utrecht")]),
    ("Bewoner van KERKSTRAAT 12, Utrecht.", [("LOCATION", "Utrecht")]),
    ("Bewoner van Kerkstraat 12-II, Utrecht.", [("LOCATION", "Utrecht")]),
    ("Bewoner van Lindenhof 5, Utrecht.", [("LOCATION", "Utrecht")]),
    ("Adres: Kerkstraat 12,\r\n  1234 AB\r\n  Utrecht", [("LOCATION", "Utrecht")]),
    ("Bewoner van Oude Markt 8, Utrecht.",
     [("ADDRESS", "Oude Markt 8"), ("LOCATION", "Utrecht")]),
])
def test_the_place_of_a_home_address_stays_masked(text, found):
    assert _gone("Utrecht", _run(text, *found).text)


@pytest.mark.parametrize("text, found, word", [
    ("De loco-burgemeester van Utrecht schrijft.",
     [("PERSON", "loco-burgemeester van Utrecht")], "loco-burgemeester van Utrecht"),
    ("De minister van Asiel en Migratie schrijft.",
     [("PERSON", "minister van Asiel en Migratie")], "minister van Asiel en Migratie"),
    ("Volgens de IND en het COA.", [("ORGANIZATION", "IND"), ("ORGANIZATION", "het COA")],
     "het COA"),
    ("Het Rijk betaalt.", [("ORGANIZATION", "Het Rijk")], "Het Rijk"),
    ("Opvang in Ter Apel en Den Haag.",
     [("LOCATION", "Ter Apel"), ("LOCATION", "Den Haag")], "Ter Apel"),
])
def test_what_is_public_stays_readable(text, found, word):
    assert word in _run(text, *found).text


def test_a_deny_rule_wins_over_a_public_name(tmp_path):
    for name in ("allow.json", "public-names.json"):
        shutil.copy(LIJSTEN / name, tmp_path / name)
    (tmp_path / "deny.json").write_text(json.dumps({"LOCATION": ["\\bHuizen\\b"]}))
    r = _run("Opvang in Huizen.", ("LOCATION", "Huizen"), lists=DetectionLists.load(tmp_path))
    assert "Huizen" not in r.text


def test_no_woonplaats_starts_with_a_particle_unless_a_municipality():
    data = json.loads((LIJSTEN / "public-names.json").read_text(encoding="utf-8"))
    gemeenten = {g.casefold() for g in data["gemeenten"]}
    bad = [w for w in data["woonplaatsen"]
           if re.match(r"(?i)(de|den|der|ter|ten|te|van|het|'t) ", w)
           and w.casefold() not in gemeenten]
    assert not bad, bad[:5]


def test_the_build_is_deterministic():
    data = json.loads((LIJSTEN / "public-names.json").read_text(encoding="utf-8"))
    assert "built_at" not in data["_herkomst"]
