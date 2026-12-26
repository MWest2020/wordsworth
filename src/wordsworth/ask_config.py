# SPDX-License-Identifier: MIT
"""Settings of change contextual-passages-and-rerank, all off by default.

Read from the environment on every access, like `config.Settings`; kept apart
from it because that file is long already. An unknown value is a `ValueError`,
never a quiet default: a typo in a switch must not look like the switch is off.
"""
from __future__ import annotations

import os


def _choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    value = os.environ.get(name, default)
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, not {value!r}")
    return value


def _int(name: str, default: int, low: int = 0) -> int:
    value = int(os.environ.get(name, str(default)))
    if value < low:
        raise ValueError(f"{name} must be at least {low}, not {value}")
    return value


class AskSettings:
    @property
    def sources(self) -> str:
        """What `/ask` hands the model: "documents" (whole texts, today) or
        "passages" (the best passages of the hybrid hits)."""
        return _choice("WORDSWORTH_ASK_SOURCES", "documents", ("documents", "passages"))

    @property
    def width(self) -> int:
        """How many documents stage 1 takes before their passages are ranked.
        Each ten cost one read of passage vectors (about 20 kB a passage)."""
        return _int("WORDSWORTH_ASK_WIDTH", 20, low=1)

    @property
    def rerank(self) -> bool:
        return _choice("WORDSWORTH_RERANK", "off", ("off", "on")) == "on"

    @property
    def rerank_url(self) -> str:
        return os.environ.get("WORDSWORTH_RERANK_URL", "http://reranker:8080")

    @property
    def rerank_candidates(self) -> int:
        """How many fused passages the cross-encoder reads. On CPU the cost is
        linear in this (design.md, Decision 5)."""
        return _int("WORDSWORTH_RERANK_CANDIDATES", 20, low=1)

    @property
    def rerank_max_words(self) -> int:
        """Words of each candidate the cross-encoder reads; 0 is all of it."""
        return _int("WORDSWORTH_RERANK_MAX_WORDS", 0)

    @property
    def rerank_timeout(self) -> float:
        return float(os.environ.get("WORDSWORTH_RERANK_TIMEOUT", "120"))

    @property
    def whole_dossier_tokens(self) -> int:
        """A scoped dossier at most this big (estimated tokens) is read whole;
        0 switches the rule off."""
        return _int("WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS", 0)

    @property
    def num_ctx(self) -> int:
        """The generator's window in tokens, sent to Ollama as ``num_ctx`` on
        every call (`generator.OllamaGenerator`) and the size `/ask`'s prompt
        is fitted to (`prompt_budget`). 4096 is what the cluster's Ollama
        0.6.8 runs llama3.2:3b at when none is sent (``--ctx-size 4096`` in
        its log, 2026-12-26), so setting it explicitly reloads nothing."""
        return _int("WORDSWORTH_LLM_NUM_CTX", 4096, low=256)

    @property
    def passage_context_model(self) -> str:
        return os.environ.get("WORDSWORTH_PASSAGE_CONTEXT_MODEL", "llama3.2:3b")


ask_settings = AskSettings()
