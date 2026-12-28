# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: places and government bodies stay readable;
person names, home addresses and an eenmanszaak stay masked."""
from __future__ import annotations

import json
import random
import re
import shutil
import sys
from pathlib import Path

import pytest

from wordsworth.detection_lists import DetectionLists
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.mapping_store import InMemoryMappingStore
from wordsworth.openanonymiser_driver import Entity
from wordsworth.public_names import PublicNames
from wordsworth.pseudonymizer import ReversibleAnonymizer

LIJSTEN = Path(__file__).resolve().parent.parent / "lists"
PROVINCIES = ["Groningen", "Fryslân", "Drenthe", "Overijssel", "Flevoland",
              "Gelderland", "Utrecht", "Noord-Holland", "Zuid-Holland", "Zeeland",
              "Noord-Brabant", "Limburg"]


def _detect(*found: tuple[str, str]):
    """A detector that reports every occurrence of the given (type, value)."""
    def detect(text: str) -> list[Entity]:
        return [Entity(t, v, m.start(), m.end(), "gliner", 0.9)
                for t, v in found for m in re.finditer(re.escape(v), text)]
    return detect


def _run(text: str, *found: tuple[str, str], lists=None):
    lists = lists if lists is not None else DetectionLists.load(LIJSTEN)
    return ReversibleAnonymizer(InMemoryKeyProvider(), InMemoryMappingStore(),
                                detect=_detect(*found), lists=lists).anonymize(text)


def test_the_pilot_table_keeps_its_province_names():
    """Pilot question 3 (2026-12-27): the province names of the distribution
    table were tokens, so no model could answer from the text."""
    rows = "\n".join(f"{p} {1000 + 37 * i}" for i, p in enumerate(PROVINCIES))
    text = (f"Verdeling van de 97.000 opvangplekken per provincie\n{rows}\n"
            "Contactpersoon: Jan Jansen")
    r = _run(text, *[("LOCATION", p) for p in PROVINCIES], ("PERSON", "Jan Jansen"))
    for p in PROVINCIES:
        assert p in r.text, p
    assert "[LOCATION:" not in r.text
    assert "Jan Jansen" not in r.text and "[PERSON:" in r.text
    assert r.detections["public_name"]["LOCATION"]["count"] == len(PROVINCIES)


@pytest.mark.parametrize("value", [
    "Ministerie van Asiel en Migratie", "COA", "gemeente Gooise Meren",
    "Gemeente Huizen", "provincie Noord-Holland", "Gedeputeerde Staten",
    "Raad van State", "de gemeente Utrecht", "Tweede Kamer", "Rijkswaterstaat"])
def test_a_government_body_stays_readable(value):
    r = _run(f"Een brief van {value} over de opvang.", ("ORGANIZATION", value))
    assert value in r.text


@pytest.mark.parametrize("value", ["Nederland", "Duitsland", "Bussum", "Naarden",
                                   "Den Haag", "Amsterdam", "Friesland"])
def test_a_place_or_country_stays_readable(value):
    r = _run(f"De opvang in {value} gaat door.", ("LOCATION", value))
    assert value in r.text


@pytest.mark.parametrize("text, found, gone", [
    ("Brief aan Hendrik de Vries, wonend in Vries.",
     [("PERSON", "Hendrik"), ("LOCATION", "Vries")], "Vries"),
    ("Brief aan Hendrik de Vries.", [("LOCATION", "Vries")], "Vries"),
    ("Gesproken met mevrouw Van Dongen.", [("LOCATION", "Dongen")], "Dongen"),
    ("Gesproken met J. Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Gesproken met Jan van Haarlem.", [("LOCATION", "Haarlem")], "Haarlem"),
    ("Volgens De Vries is dat zo.", [("LOCATION", "Vries")], "Vries"),
    ("Gesproken met Sanne Elst.", [("PERSON", "Sanne"), ("LOCATION", "Elst")], "Elst"),
])
def test_a_place_that_is_part_of_a_name_stays_masked(text, found, gone):
    """Many Dutch surnames are places (`de Vries`, `van Dongen`). In the name
    position the place is part of a person's name and stays masked, also when
    the detector split the name."""
    r = _run(text, *found)
    assert not re.search(r"(?<!\w)" + gone + r"(?!\w)", r.text), r.text


def test_the_place_of_a_home_address_stays_masked():
    """A person's address: street, number and postcode are masked as before,
    and the place directly after the postcode stays masked with them."""
    text = "Bewoner van Kerkstraat 12, 1234 AB Utrecht ontving de brief."
    r = _run(text, ("LOCATION", "Utrecht"))
    assert "Kerkstraat 12" not in r.text and "1234 AB" not in r.text
    assert "Utrecht" not in r.text


def test_the_place_of_an_organisations_po_box_stays_readable():
    text = "Provincie Utrecht, Postbus 80300, 3508 TH Utrecht."
    r = _run(text, ("LOCATION", "Utrecht"), ("ORGANIZATION", "Provincie Utrecht"))
    assert r.text.count("Utrecht") == 2


def test_a_role_with_a_place_is_no_name_but_a_name_with_it_is():
    r = _run("Brief van de burgemeester van Utrecht.",
             ("PERSON", "de burgemeester van Utrecht"))
    assert "de burgemeester van Utrecht" in r.text
    r = _run("Brief van burgemeester Dijksma van Utrecht.",
             ("PERSON", "burgemeester Dijksma van Utrecht"))
    assert "Dijksma" not in r.text
    r = _run("De burgemeester van Utrecht, Sharon Dijksma, schrijft.",
             ("PERSON", "Sharon Dijksma"), ("LOCATION", "Utrecht"))
    assert "Utrecht" in r.text and "Dijksma" not in r.text


@pytest.mark.parametrize("value", ["Jansen Advies", "Bakkerij Utrecht",
                                   "Jansen Advies Utrecht"])
def test_a_company_stays_masked_an_eenmanszaak_hides_there(value):
    """The existing rule: organisations are exempt by NAME, never as a type. The
    gazetteer holds government bodies only; a company is never in it."""
    r = _run(f"Factuur van {value}.", ("ORGANIZATION", value))
    assert value not in r.text


@pytest.mark.parametrize("typ", ["PERSON", "ADDRESS", "EMAIL", "PHONE_NUMBER"])
def test_other_types_are_never_exempt(typ):
    r = _run("Gezien in Utrecht.", (typ, "Utrecht"))
    assert "Utrecht" not in r.text


def test_the_public_names_are_in_the_lists_hash(tmp_path):
    for name in ("allow.json", "deny.json"):
        shutil.copy(LIJSTEN / name, tmp_path / name)
    without = DetectionLists.load(tmp_path)
    assert not without.public
    r = _run("Opvang in Gelderland.", ("LOCATION", "Gelderland"), lists=without)
    assert "Gelderland" not in r.text            # no list: masked, the safe side
    shutil.copy(LIJSTEN / "public-names.json", tmp_path / "public-names.json")
    with_ = DetectionLists.load(tmp_path)
    assert with_.hash != without.hash


def test_a_list_without_provenance_is_refused(tmp_path):
    data = json.loads((LIJSTEN / "public-names.json").read_text(encoding="utf-8"))
    del data["_herkomst"]
    (tmp_path / "public-names.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="_herkomst"):
        PublicNames.load(tmp_path)
    data = json.loads((LIJSTEN / "public-names.json").read_text(encoding="utf-8"))
    data["provincies"] = []
    (tmp_path / "public-names.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="provincies"):
        PublicNames.load(tmp_path)


def test_the_shipped_list_says_where_it_came_from():
    data = json.loads((LIJSTEN / "public-names.json").read_text(encoding="utf-8"))
    sources = {s["source"]: s for s in data["_herkomst"]["sources"]}
    assert {"cbs_woonplaatsen", "cbs_woonplaatsnamen", "roo", "wikidata_landen"} <= set(sources)
    assert all(re.fullmatch(r"[0-9a-f]{64}", s["sha256"]) for s in sources.values())
    assert sorted(data["provincies"]) == sorted(PROVINCIES)
    assert len(data["gemeenten"]) >= 340
    assert all(s["reden"] for s in data["_herkomst"]["supplement"])


def _seeded_people() -> list[tuple[str, str]]:
    sys.path.insert(0, str(LIJSTEN.parent))
    from scripts.eval.generate_ground_truth import TOPICS, build

    rng = random.Random(20260917)
    topics = list(TOPICS)
    out = []
    for i in range(120):
        doc = build(f"doc-{i:04d}", topics[i % len(topics)], rng)
        out += [(doc.text, doc.text[e["start"]:e["end"]]) for e in doc.entities
                if e["type"] == "PERSON"]
    return out


@pytest.mark.parametrize("with_person", [True, False])
def test_no_seeded_surname_survives_as_a_place(with_person):
    """The brake, as for the allow list: on the evaluation corpus, every word of
    a seeded person's name that is also a place is reported as LOCATION (the
    worst case: the detector took the surname for a village), with and without
    the full name also found as PERSON. None may survive."""
    public = DetectionLists.load(LIJSTEN).public
    exercised = 0
    for text, name in _seeded_people():
        words = [w for w in name.split() if len(w) >= 3 and public.kind(w) == "place"]
        if not words:
            continue
        exercised += 1
        found = [("LOCATION", w) for w in words]
        if with_person:
            found.append(("PERSON", name.split()[0]))
        r = _run(text, *found)
        for w in words:
            assert not re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", r.text), (name, w)
    assert exercised, "no seeded name holds a place; the brake tests nothing"
