# SPDX-License-Identifier: MIT
"""The window estimate of the evaluation: the end of the prompt survives."""
from wordsworth.eval.context_metrics import in_window


def test_short_sources_all_fit():
    assert in_window([("a", "kort"), ("b", "ook kort")], "vraag") == {"a", "b"}


def test_long_sources_lose_the_first_not_the_last():
    long = "x" * 20000                      # about 7,000 tokens: past the window
    assert in_window([("first", long), ("last", "kort")], "vraag") == {"last"}
    assert in_window([("first", "kort"), ("last", long)], "vraag") == set()
