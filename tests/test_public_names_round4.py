# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: the fourth review round of #660, and the cost of
the guard on a long document."""
from __future__ import annotations

import re
import time

import pytest

from test_public_names import _run
from wordsworth.detection_lists import DetectionLists
from wordsworth.openanonymiser_driver import Entity
from test_public_names import LIJSTEN


def _gone(word: str, text: str) -> bool:
    return not re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text)


@pytest.mark.parametrize("text, found, word", [
    ("Met vriendelijke groet, Jan Limburg", [("PERSON", "Jan"), ("LOCATION", "Limburg")], "Limburg"),
    ("Limburg, Jan (afdeling Vergunningen)", [("LOCATION", "Limburg")], "Limburg"),
    ("DE HEER LIMBURG heeft bezwaar gemaakt.", [("LOCATION", "LIMBURG")], "LIMBURG"),
    ("Erica van Limburg heeft dit ondertekend.", [("LOCATION", "Limburg")], "Limburg"),
    ("Verzoeker, wonende te Apeldoorn aan de Kerkstraat 12, stelt dat.",
     [("ADDRESS", "Kerkstraat 12"), ("LOCATION", "Apeldoorn")], "Apeldoorn"),
    ("Betrokkene woont op Noordeinde 12 bis te Den Haag.", [("LOCATION", "Den Haag")], "Den Haag"),
    ("Na overleg met te Winkel is besloten.", [("LOCATION", "Winkel")], "Winkel"),
    ("Volgens wethouder te Winkel klopt dit niet.", [("LOCATION", "Winkel")], "Winkel"),
    ("Akkoord, zie reactie wethouder van Dongen.", [("PERSON", "wethouder van Dongen")], "Dongen"),
    ("Bakker 10\nBergen 12\nBuren 14\nJansen 16",
     [("LOCATION", "Bergen"), ("LOCATION", "Buren")], "Bergen"),
    ("Advies van Rob over het dossier.", [("ORGANIZATION", "Rob")], "Rob"),
    # Round five: a surname that starts with `in`/`uit`.
    ("Geachte mevrouw In 't Veld, uw bezwaar is ontvangen.", [("LOCATION", "'t Veld")], "'t Veld"),
    ("Jan in 't Veld heeft het verzoek ingediend.",
     [("PERSON", "Jan"), ("LOCATION", "'t Veld")], "'t Veld"),
    ("Mevrouw Uit den Bosch heeft bezwaar gemaakt.", [("LOCATION", "den Bosch")], "den Bosch"),
    ("Piet uit den Bosch is aanwezig.", [("LOCATION", "den Bosch")], "den Bosch"),
    # Round six: title-cased particles after a title, an address that holds the
    # place, an address on the line above.
    ("Gesproken met Dhr. Uit Den Bosch.", [("LOCATION", "Den Bosch")], "Den Bosch"),
    ("Bewoner Kerkstraat 12 Utrecht schreef.",
     [("ADDRESS", "Kerkstraat 12 Utrecht"), ("LOCATION", "Utrecht")], "Utrecht"),
    ("Spui 12-1,\n          in Amsterdam", [("ADDRESS", "Spui 12-1"), ("LOCATION", "Amsterdam")],
     "Amsterdam"),
])


def test_round_four_stays_masked(text, found, word):
    assert _gone(word, _run(text, *found).text)


def test_in_den_haag_stays_readable():
    assert "Den Haag" in _run("De opvang in Den Haag gaat door.", ("LOCATION", "Den Haag")).text


def test_a_deny_rule_in_other_case_still_wins():
    lists = DetectionLists.load(LIJSTEN)
    ents = [Entity("LOCATION", "Limburg", 0, 7, "list", 1.0),
            Entity("LOCATION", "LIMBURG", 20, 27, "gliner", 0.9)]
    kept, _, public = lists.apply_detailed("Limburg tekende. ... LIMBURG", ents)
    assert len(kept) == 2 and not public


def test_the_guard_is_linear_on_a_long_document():
    """Bounded slices and one address pattern: no quadratic work per hit."""
    lists = DetectionLists.load(LIJSTEN)
    text = (" " * 10000 + "Hoorn\n") + "het bureau is gevestigd te Utrecht en meer tekst " * 7000
    text += "\n".join(("Utrecht 120", "Arnhem 340")[i % 2] for i in range(20000))
    names = DetectionLists.load(LIJSTEN).public
    import json
    gemeenten = json.loads((LIJSTEN / "public-names.json").read_text("utf-8"))["gemeenten"]
    text += "\n" + " ".join(f"in {g}," for g in gemeenten) * 3
    ents = [Entity("LOCATION", v, 0, 0, "gliner", 0.9) for v in ("Hoorn", "Utrecht", "Arnhem")]
    ents += [Entity("LOCATION", g, 0, 0, "gliner", 0.9) for g in gemeenten]
    ents += [Entity("ADDRESS", f"Kerkstraat {i}", 0, 0, "gliner", 0.9) for i in range(2000)]
    assert names
    t0 = time.monotonic()
    lists.apply_detailed(text, ents)
    assert time.monotonic() - t0 < 60


@pytest.mark.parametrize("text, found, word", [
    ("Kerkstraat 12, 6131 AA Sittard-Geleen. Opvang in Sittard.",
     [("LOCATION", "Sittard-Geleen"), ("LOCATION", "Sittard")], "Sittard"),
    ("Bewoner van Kerkstraat 12a, Utrecht.", [("ADDRESS", "Kerkstraat 12"), ("LOCATION", "Utrecht")],
     "Utrecht"),
])
def test_round_eight_stays_masked(text, found, word):
    r = _run(text, *found)
    assert not re.search(r"(?<![\w-])" + re.escape(word) + r"(?![\w-])", r.text), r.text
