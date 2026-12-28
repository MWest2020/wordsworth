# SPDX-License-Identifier: MIT
"""public-names-are-not-pii: the brake on the evaluation corpus, as for the
allow list (`test_allow_list_veiligheid.py`)."""
from __future__ import annotations

import random
import re
import sys

import pytest

from test_public_names import LIJSTEN, _run
from wordsworth.detection_lists import DetectionLists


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


@pytest.mark.parametrize("with_person", ["none", "first name", "full name"])
def test_no_seeded_surname_survives_as_a_place(with_person):
    """The brake, as for the allow list: on the evaluation corpus, every word of
    a seeded person's name that is also a place is reported as LOCATION (the
    worst case: the detector took the surname for a village), with nothing else,
    with the first name or with the full name also found as PERSON. None may survive."""
    public = DetectionLists.load(LIJSTEN).public
    exercised = 0
    for text, name in _seeded_people():
        words = [w for w in name.split() if len(w) >= 3 and public.kind(w) in ("town", "region")]
        if not words:
            continue
        exercised += 1
        found = [("LOCATION", w) for w in words]
        if with_person == "first name":
            found.append(("PERSON", name.split()[0]))
        elif with_person == "full name":
            found.append(("PERSON", name))
        r = _run(text, *found)
        for w in words:
            assert not re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", r.text), (name, w)
    assert exercised, "no seeded name holds a place; the brake tests nothing"
