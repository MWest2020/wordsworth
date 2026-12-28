# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: the third review round of #660."""
from __future__ import annotations

import re

import pytest

from test_public_names import _run


def _gone(word: str, text: str) -> bool:
    return not re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.IGNORECASE)


@pytest.mark.parametrize("text, found, word", [
    ("Het bezwaar van Hoorn wordt ongegrond verklaard.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("De brief van Vries is ontvangen.", [("LOCATION", "Vries")], "Vries"),
    ("De advocaat van Hoorn verzoekt om uitstel.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Brief van Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Pagina 1\n\fMet vriendelijke groet,\n\nHoorn\nWethouder", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Met vriendelijke groet,\n\nHoorn\nGemeente Utrecht", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Met vriendelijke groet,\n\nHoorn\n\n2", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Gesproken met Jan te Winkel.", [("LOCATION", "Winkel")], "Winkel"),
    ("Te Winkel dient bezwaar in.", [("LOCATION", "Winkel")], "Winkel"),
    ("Ik heb de stukken via Hoorn ontvangen.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Mail doorgestuurd naar Vries.", [("LOCATION", "Vries")], "Vries"),
    ("Geschil tussen de gemeente Utrecht en Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Overleg met de Belastingdienst en Elst.", [("LOCATION", "Elst")], "Elst"),
    ("Overleg met de buren en Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Directeur van Veen tekende.", [("PERSON", "Directeur van Veen")], "Veen"),
    ("Wethouder JAN VAN DONGEN opende. Later besloot wethouder van Dongen.",
     [("PERSON", "JAN VAN DONGEN"), ("PERSON", "wethouder van Dongen")], "Dongen"),
    ("Wethouder Jan van Dongen opende. Besluit van wethouder van Dongen.",
     [("PERSON", "Jan van Dongen"), ("PERSON", "wethouder van Dongen.")], "Dongen"),
    ("Bewoner van Laan van Meerdervoort 12 te Den Haag.", [("LOCATION", "Den Haag")], "Den Haag"),
    ("Bewoner van Overtoom 120 in Amsterdam.", [("LOCATION", "Amsterdam")], "Amsterdam"),
    ("Bewoner van Nieuwendijk 12 te Amsterdam.", [("LOCATION", "Amsterdam")], "Amsterdam"),
    ("Bewoner van Kerkstraat 12 boven te Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Kerkstraat 12/14 te Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("De aanvrager, wonende te Utrecht, Kerkstraat 12, verzoekt.",
     [("LOCATION", "Utrecht")], "Utrecht"),
    ("Gesproken met mevrouw Jansen-Stark.", [("ORGANIZATION", "Stark")], "Stark"),
    ("Gesproken met dhr. v.d. Polen.", [("LOCATION", "Polen")], "Polen"),
    ("Gesproken met Jan v.d. Zweden.", [("LOCATION", "Zweden")], "Zweden"),
    ("Gesproken met J van Zweden.", [("LOCATION", "Zweden")], "Zweden"),
    ("Gesproken met Chr. van Polen.", [("LOCATION", "Polen")], "Polen"),
    ("Gesproken met hr. Limburg.", [("LOCATION", "Limburg")], "Limburg"),
    ("Naam\tBedrag\nJansen\t450\nHoorn\t120", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Vries, 12-04-1985", [("LOCATION", "Vries")], "Vries"),
])
def test_round_three_stays_masked(text, found, word):
    assert _gone(word, _run(text, *found).text)


def test_an_occurrence_in_capitals_vetoes_the_value():
    """`HOORN` after a title masks `Hoorn` (the capitals themselves were never
    detected here, so they stay as the detector left them)."""
    r = _run("Opvang in Hoorn.\n\nAan: DHR. HOORN", ("LOCATION", "Hoorn"))
    assert "in Hoorn" not in r.text


@pytest.mark.parametrize("text, found, word", [
    ("De loco-burgemeester van Utrecht schrijft.",
     [("PERSON", "loco-burgemeester van Utrecht")], "Utrecht"),
    ("Provinciale Staten van Utrecht besloten.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Groningen 120 MW\nFryslân 85 MW\nDrenthe 60 MW", [("LOCATION", "Fryslân")], "Fryslân"),
])
def test_round_three_stays_readable(text, found, word):
    assert word in _run(text, *found).text
