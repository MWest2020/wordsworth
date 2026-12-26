# SPDX-License-Identifier: MIT
"""A short context in front of a passage (change contextual-passages-and-rerank).

A passage like "de kosten stijgen met 3%" names no project and no year; the
document it came from does. A context is one or two sentences that say what the
document is -- the kind of document, the decision or subject, the organisation,
the date -- written by a local model, and put in front of the passage for both
its keyword match and its embedding.

What the model sees is the document's own de-identified text and nothing else:
no file name, no dossier title, no decision page. Those are not in the text, and
on the Woo collection they are the evaluation's queries, so feeding them in
would measure the questions against themselves.

Two kinds, both measured:

- ``document``: one context per document, from its head (``HEAD_CHARS``),
  prepended to every passage of it. One model call per document.
- ``passage``: one context per passage, from the head and the passage. One
  model call per passage -- the shape of the study this change follows, and on
  CPU several times the cost.

A context that cannot be written is a `ContextError`, never an empty context:
a passage without its context would be ranked by a different rule than its
neighbours, with nothing to say so.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol, runtime_checkable

from . import summaries
from .ask_config import ask_settings
from .config import settings

#: Raised on change: a context is stored with the version of the prompt that
#: wrote it, and a new prompt means new contexts, not a mix.
PROMPT_VERSION = "ctx-v1"
#: How much of the document the model reads. The head carries the subject at
#: this kind of document (the same reasoning as `generator._SUMMARY_CHARS`), and
#: on CPU the prompt length is the cost: measured, prefill runs at single-digit
#: tokens per second on the agent host (design.md, Decision 5).
HEAD_CHARS = 1200
MAX_CONTEXT_CHARS = 600

_ASK = ("Schrijf alleen wat in de tekst staat; verzin niets. Neem GEEN codes "
        "tussen blokhaken over (zoals [PERSOON:3fa9c2d1]). "
        'Antwoord met JSON: {"context": "<tekst>"}.')


class ContextError(RuntimeError):
    """No usable context: the model failed, or answered without one."""


class ContextUnavailable(ContextError):
    """The model did not answer at all (unreachable, timed out, an HTTP
    error): about the service, not about this document, so a caller that
    records a failed document must not record this as one."""


def document_prompt(text: str) -> str:
    return ("Hieronder staat het begin van een overheidsdocument.\n<document>\n"
            f"{text[:HEAD_CHARS]}\n</document>\n"
            "Schrijf in een of twee korte zinnen, in het Nederlands, wat dit "
            "document is: het soort stuk, het besluit of onderwerp, de gemeente "
            "of organisatie, en de datum als die erin staat. " + _ASK)


def passage_prompt(text: str, passage: str) -> str:
    # The head comes first and is the same for every passage of a document, so
    # a model server that caches the prompt prefix reads it once.
    return ("Hieronder staat het begin van een overheidsdocument.\n<document>\n"
            f"{text[:HEAD_CHARS]}\n</document>\n"
            f"Dit is een passage uit hetzelfde document:\n<passage>\n{passage}\n</passage>\n"
            "Schrijf in een of twee korte zinnen, in het Nederlands, de context "
            "van deze passage binnen het document: het soort stuk, het besluit "
            "of onderwerp, de gemeente of organisatie, en de datum als die "
            "erin staat. " + _ASK)


def contextual(context: str, passage: str) -> str:
    """The text that is matched and embedded: the context, then the passage."""
    return f"{context}\n\n{passage}"


def parse(raw: str) -> str:
    """The context out of the model's JSON answer, or a `ContextError`."""
    try:
        answer = json.loads(raw)
    except Exception as exc:
        raise ContextError(f"context is not JSON: {type(exc).__name__}") from exc
    if not isinstance(answer, dict):
        raise ContextError("context answer is not a JSON object")
    value = answer.get("context")
    if not isinstance(value, str) or not value.strip():
        raise ContextError("model answered without a context")
    # The tokens go out AFTER generation, as for a summary (`summaries.clean`):
    # a token the model invents resolves to someone, just not someone in this
    # document. The prompt asks the model not to copy them; this is the
    # guarantee, and the test is on this.
    value = summaries.clean(value)
    if not value:
        raise ContextError("context held nothing but pseudonym tokens")
    if len(value) > MAX_CONTEXT_CHARS:
        raise ContextError(f"context of {len(value)} chars, max {MAX_CONTEXT_CHARS}")
    return value


@runtime_checkable
class ContextWriter(Protocol):
    model: str

    def write(self, prompt: str) -> str: ...


class OllamaContextWriter:
    """Local Ollama, temperature 0 and a fixed seed: the same text gives the
    same context, so a re-run of ingest does not move the ranking."""

    def __init__(self, url: str, model: str, timeout: float = 900.0,
                 num_thread: int | None = None):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout
        self.options = {"temperature": 0, "seed": 1, "num_predict": 200,
                        "num_ctx": 4096}
        if num_thread:
            self.options["num_thread"] = num_thread

    @classmethod
    def from_config(cls) -> "OllamaContextWriter":
        return cls(settings.ollama_url, ask_settings.passage_context_model,
                   timeout=settings.llm_timeout)

    def write(self, prompt: str) -> str:
        payload = json.dumps({"model": self.model, "prompt": prompt, "stream": False,
                              "format": "json", "options": self.options}).encode()
        req = urllib.request.Request(f"{self.url}/api/generate", data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            # A 4xx is about this request (this document); a 5xx about the service.
            cls = ContextUnavailable if exc.code >= 500 else ContextError
            raise cls(f"ollama context failed: HTTP {exc.code}") from exc
        except Exception as exc:          # unreachable, timed out, cut off
            raise ContextUnavailable(f"ollama context failed: {type(exc).__name__}") from exc
        try:
            raw = json.loads(body)["response"]
        except Exception as exc:          # an envelope that is not Ollama's
            raise ContextError(f"ollama context answer unreadable: {type(exc).__name__}") from exc
        return parse(raw)


class FixedContextWriter:
    """Test double: the first words of the document in the prompt, no model."""

    model = "fixed"

    def write(self, prompt: str) -> str:
        body = prompt.split("<document>\n", 1)[-1].split("\n</document>", 1)[0]
        return "Uit: " + " ".join(body.split()[:8])
