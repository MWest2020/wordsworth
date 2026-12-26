# SPDX-License-Identifier: MIT
"""Passage contexts: what the model sees, and every bad answer an error."""
import json

import pytest

from wordsworth import passage_context as pc


def test_prompts_hold_the_document_head_and_nothing_else():
    text = "Besluit Woo-verzoek gemeente Winterswijk. " + "x" * 5000
    prompt = pc.document_prompt(text)
    assert text[:pc.HEAD_CHARS] in prompt
    assert text[:pc.HEAD_CHARS + 1] not in prompt
    passage = pc.passage_prompt(text, "de kosten stijgen")
    assert "<passage>\nde kosten stijgen\n</passage>" in passage
    # The head comes first, so a prefix cache serves every passage of a document.
    assert passage.split("</document>")[0] == prompt.split("</document>")[0]


@pytest.mark.parametrize("raw", ["not json", json.dumps({"context": ""}),
                                 json.dumps({"context": "   "}), json.dumps({"other": "x"}),
                                 json.dumps({"context": 3}),
                                 json.dumps({"context": "w " * pc.MAX_CONTEXT_CHARS})])
def test_every_bad_answer_is_a_context_error(raw):
    with pytest.raises(pc.ContextError):
        pc.parse(raw)


def test_good_answer_is_normalised():
    assert pc.parse(json.dumps({"context": " Een besluit\nvan de provincie. "})) == \
        "Een besluit van de provincie."


def test_contextual_text_puts_the_context_first():
    assert pc.contextual("Besluit X.", "de kosten") == "Besluit X.\n\nde kosten"


def test_ollama_writer_failure_is_a_context_error(monkeypatch):
    def boom(*a, **k):
        raise OSError("refused")
    monkeypatch.setattr(pc.urllib.request, "urlopen", boom)
    with pytest.raises(pc.ContextUnavailable):
        pc.OllamaContextWriter("http://127.0.0.1:1", "m").write("p")


def test_fixed_writer_reads_only_the_document_block():
    w = pc.FixedContextWriter()
    assert isinstance(w, pc.ContextWriter)
    assert w.write(pc.document_prompt("Besluit over de boom")) == "Uit: Besluit over de boom"


def test_pseudonym_tokens_are_taken_out_after_generation():
    raw = json.dumps({"context": "Brief van [PERSOON:3fa9c2d1] over locatie 9e9d0346."})
    got = pc.parse(raw)
    assert "3fa9c2d1" not in got and "9e9d0346" not in got
    assert got.startswith("Brief van")


def test_a_context_of_only_tokens_is_an_error():
    with pytest.raises(pc.ContextError):
        pc.parse(json.dumps({"context": "[PERSOON:3fa9c2d1]"}))
