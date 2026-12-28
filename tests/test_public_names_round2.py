# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: the second review round of #660. Towns are
readable only in a context known to be about a place; anything else keeps
them masked."""
from __future__ import annotations

import re

import pytest

from test_public_names import _run


def _gone(word: str, text: str) -> bool:
    return not re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.IGNORECASE)


@pytest.mark.parametrize("text, found, word", [
    ("Bewoner van Kerkstraat 12, 2514 AB 's-Gravenhage ontving de brief.",
     [("LOCATION", "'s-Gravenhage")], "'s-Gravenhage"),
    ("Gesproken met wethouder van de Beek.", [("PERSON", "wethouder van de Beek")], "Beek"),
    ("Directeur van de Vries tekende.", [("PERSON", "Directeur van de Vries")], "Vries"),
    ("Wethouder Jan van Dongen opende. Later besloot wethouder van Dongen.",
     [("PERSON", "Jan van Dongen"), ("PERSON", "wethouder van Dongen")], "Dongen"),
    ("Brief aan Jan de Stark.", [("ORGANIZATION", "Stark")], "Stark"),
    ("Brief aan Jan den Bosch.", [("LOCATION", "den Bosch")], "Bosch"),
    ("Volgens de Bilt is dat zo.", [("LOCATION", "de Bilt")], "Bilt"),
    ("Adres: 1234 AB te Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Kerkstraat 12a te Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Kerkstraat 12 (Utrecht).", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Kerkstraat 12 huis, Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Kerkstraat nr. 12, Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Bewoner van Laan van Meerdervoort 12, Den Haag.", [("LOCATION", "Den Haag")], "Den Haag"),
    ("Betreft: VAN 'T VEEN", [("LOCATION", "VEEN")], "VEEN"),
    ("Gesproken met Jan van \u2019t Veen.", [("LOCATION", "Veen")], "Veen"),
    ("Gesproken met Jan v.d. Beek.", [("LOCATION", "Beek")], "Beek"),
    ("Gesproken met mevr. te Beek.", [("LOCATION", "Beek")], "Beek"),
    ("Gesproken met J van Dongen.", [("LOCATION", "Dongen")], "Dongen"),
    ("Volgens Hoorn-Jansen is dat zo.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Gesproken met mevrouw Jansen\u2013Hoorn.", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Aanwezig: DONGEN, JAN VAN", [("LOCATION", "DONGEN")], "DONGEN"),
    ("Aanwezig: Vries, mw. H. de", [("LOCATION", "Vries")], "Vries"),
    ("Met Sanne gesproken. SANNE ELST tekende.",
     [("PERSON", "Sanne"), ("LOCATION", "ELST")], "ELST"),
    ("Met vriendelijke groet,\n\nHoorn\nWethouder", [("LOCATION", "Hoorn")], "Hoorn"),
    ("Hoorn vraagt of de motie wordt aangehouden.", [("LOCATION", "Hoorn")], "Hoorn"),
])
def test_a_town_in_a_personal_or_unknown_context_stays_masked(text, found, word):
    assert _gone(word, _run(text, *found).text)


@pytest.mark.parametrize("text, found, word", [
    ("De IND heeft besloten.", [("ORGANIZATION", "IND")], "IND"),
    ("De Belastingdienst informeert.", [("ORGANIZATION", "Belastingdienst")], "Belastingdienst"),
    ("Van Groningen tot Limburg.", [("LOCATION", "Limburg")], "Limburg"),
    ("Het bureau is gevestigd te Utrecht.", [("LOCATION", "Utrecht")], "Utrecht"),
    ("Aandeel van Groningen: 3.555", [("LOCATION", "Groningen")], "Groningen"),
    ("Amsterdam 850\nUtrecht 600", [("LOCATION", "Amsterdam"), ("LOCATION", "Utrecht")],
     "Utrecht"),
    ("Rotterdam 1200\nDen Haag 900", [("LOCATION", "Den Haag")], "Den Haag"),
    ("Zie bladzijde 2\nGroningen 3.555\nFryslân 3.810", [("LOCATION", "Groningen")],
     "Groningen"),
    ("Groningen 120 MW\nFryslân 85 MW", [("LOCATION", "Fryslân")], "Fryslân"),
    ("Bussum, 12 mei 2022", [("LOCATION", "Bussum")], "Bussum"),
    ("Postbus 1000\n1400 BA Bussum", [("LOCATION", "Bussum")], "Bussum"),
    ("De opvang in Huizen, Laren en Blaricum.",
     [("LOCATION", "Huizen"), ("LOCATION", "Laren"), ("LOCATION", "Blaricum")], "Laren"),
    ("Huizen\nLaren\nBlaricum", [("LOCATION", "Laren")], "Laren"),
])
def test_a_public_context_keeps_the_name_readable(text, found, word):
    assert word in _run(text, *found).text
