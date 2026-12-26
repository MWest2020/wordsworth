# SPDX-License-Identifier: MIT
"""What `/ask` hands the model fits the model's window, or the request fails.

Ollama cuts a prompt longer than its window without an error and keeps the
*end* (wordsworth #653, checked on the cluster's Ollama 0.6.8): the
instructions and the best-ranked sources, which come first, are what goes.
So the prompt is sized here, before the call, against the window that is set
explicitly on every call (`ask_config.num_ctx`):

- the instructions and the question always go in whole; if they alone leave
  no room for the answer, the request is refused (`PromptTooLong`);
- sources go in by rank, whole, while they fit; the first one that does not
  fit is cut at a word boundary if a useful part of it fits, and every source
  after it is dropped -- never a lower-ranked one in its place;
- what was dropped or cut is reported with the answer, never hidden.

Sizes are estimates (characters / `CHARS_PER_TOKEN`, rounded towards "too
big"); `OllamaGenerator` checks the count Ollama reports afterwards and fails
when the prompt reached the window anyway.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .generator import Source, _prompt

#: Characters per token of the local model (llama3.2) on Dutch text. Measured
#: 2026-12-26: 5,444 characters were 1,896 tokens on the agent host (2.9), and
#: on the cluster's Ollama 0.6.8 1,910 characters were 644 tokens with the chat
#: template (3.0). Rounded down so the estimate errs towards "too big".
CHARS_PER_TOKEN = 2.8
#: Tokens around each source: the bracketed id (a uuid is dense in tokens)
#: and the blank lines between sources.
PER_SOURCE = 30
#: Tokens the model's chat template adds around the prompt (llama3.2: a
#: system header with a date, the user and assistant headers; about 35).
TEMPLATE = 64
#: A source is cut only when at least this many tokens of its text fit;
#: less than that is a heading at best, and it is dropped instead.
MIN_CUT = 64


class PromptTooLong(ValueError):
    """The question and the instructions alone do not leave room for an
    answer: refused before the model is called, never sent to be cut."""


@dataclass
class Fit:
    sources: list[Source]
    num_ctx: int
    estimated_tokens: int
    dropped: list[str] = field(default_factory=list)
    cut: str | None = None

    def report(self) -> dict:
        return {"num_ctx": self.num_ctx, "estimated_prompt_tokens": self.estimated_tokens,
                "sources_sent": len(self.sources), "sources_dropped": self.dropped,
                "source_cut": self.cut}


def tokens(text: str) -> int:
    """Estimated tokens of ``text`` for the local model."""
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def _cut(text: str, chars: int) -> str:
    """The first ``chars`` characters of ``text``, ended at a word boundary."""
    head = text[:chars]
    space = head.rfind(" ")
    return head[:space] if space > chars // 2 else head


def fit(query: str, sources: list[Source], num_ctx: int, num_predict: int) -> Fit:
    limit = num_ctx - num_predict
    used = tokens(_prompt(query, [])) + TEMPLATE
    if used > limit:
        raise PromptTooLong(
            f"the question is too long for the model's window: about {used} tokens with "
            f"the instructions, {limit} available ({num_ctx} less {num_predict} for the answer)")
    kept: list[Source] = []
    cut: str | None = None
    for source in sources:
        size = tokens(source.text) + PER_SOURCE
        if used + size <= limit:
            kept.append(source)
            used += size
            continue
        room = limit - used - PER_SOURCE
        if room >= MIN_CUT:
            text = _cut(source.text, int(room * CHARS_PER_TOKEN))
            kept.append(Source(source.document_id, text))
            used += tokens(text) + PER_SOURCE
            cut = source.document_id
        break
    if sources and not kept:
        raise PromptTooLong(
            f"no source fits beside the question: about {used} of {limit} tokens are "
            f"the instructions and the question; ask a shorter question")
    dropped =[s.document_id for s in sources[len(kept):]]
    return Fit(kept, num_ctx, used, dropped, cut)
