# SPDX-License-Identifier: MIT
"""The token estimate of `prompt_budget` against what production evaluated."""
from wordsworth import prompt_budget
from wordsworth.prompt_budget import tokens


def test_the_estimate_is_not_below_what_production_evaluated():
    """The first production /ask over passages: 9,036 characters, evaluated by
    Ollama 0.6.8 as 3,512 tokens with the chat template (2026-12-26)."""
    assert tokens("x" * 9036) + prompt_budget.TEMPLATE >= 3512


def test_tokens_and_chars_agree_with_the_ratio():
    for room in range(500):
        c = prompt_budget._chars(room)
        assert tokens("x" * c) <= room < tokens("x" * (c + 1))
    assert tokens("x" * int(1000 * prompt_budget.CHARS_PER_TOKEN)) == 1000
