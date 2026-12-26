"""Answer-generation seam. Local inference only (Ollama). The LLM *advises*: it
phrases an answer over sources retrieval already chose, and cites their ids —
the deterministic guard in `rag.py` decides which citations survive.

A failed generation is a HARD error (GenerationError) — never a silent cloud
fallback (the no-silent-fallback / no-cloud invariants)."""
from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from .config import settings


@dataclass
class Source:
    document_id: str
    text: str  # de-identified passage handed to the model


@dataclass
class Answer:
    text: str
    citations: list[str] = field(default_factory=list)  # verified in rag.py
    #: What `prompt_budget` sent, dropped and cut (`Fit.report`); set by `rag.ask`.
    budget: dict | None = None


class GenerationError(Exception):
    """Raised when an answer cannot be produced. Never fall back to a remote API."""


@runtime_checkable
class Generator(Protocol):
    #: Welk model schrijft: de herkomst die bij een label wordt opgeslagen.
    model: str

    def generate(self, query: str, sources: list[Source]) -> Answer: ...

    def summarise(self, text: str) -> str:
        """Een korte samenvatting van één document.

        Een eigen methode en geen `generate()` met "vat dit samen" als vraag:
        die prompt vraagt om een ANTWOORD met bronvermeldingen, en dan krijg je
        antwoord-vormige tekst over een vraag die niemand stelde.
        """
        ...

    def label(self, prompt: str) -> dict:
        """Het JSON-antwoord op een label-prompt (`topic_labels.prompt`).

        Geeft het object zoals het model het schreef; nakijken doet
        `topic_labels.validate`. Geen JSON-object is een GenerationError.
        """
        ...


def _prompt(query: str, sources: list[Source]) -> str:
    blocks = "\n\n".join(f"[{s.document_id}]\n{s.text}" for s in sources)
    return (
        "Beantwoord de vraag UITSLUITEND op basis van de bronnen hieronder. "
        "Elke bron begint met haar id tussen blokhaken. Verzin niets; citeer de "
        "id van elke bron die je gebruikt. Als de bronnen geen antwoord geven, "
        "laat 'citations' leeg. Antwoord met JSON: "
        '{"answer": "<tekst>", "citations": ["<id>", ...]}.\n\n'
        f"BRONNEN:\n{blocks}\n\nVRAAG: {query}"
    )


#: Hoeveel tekst het model van een document te zien krijgt voor een
#: samenvatting. Een Woo-besluit van veertig pagina's past niet in een
#: contextvenster van een 3b-model, en de kop draagt bij dit soort stukken het
#: onderwerp — datum, kenmerk, waar het over gaat.
_SUMMARY_CHARS = 6000


def _summary_prompt(text: str) -> str:
    return (
        "Vat het document hieronder samen in maximaal twee zinnen, in het "
        "Nederlands. Schrijf alleen wat er staat; verzin niets. "
        "Neem GEEN codes tussen blokhaken over (zoals [PERSOON:3fa9c2d1]); "
        "schrijf daar 'de betrokkene', 'het adres' of iets dergelijks. "
        'Antwoord met JSON: {"samenvatting": "<tekst>"}.\n\n'
        f"DOCUMENT:\n{text[:_SUMMARY_CHARS]}"
    )


class OllamaGenerator:
    """Local Ollama generation. No cloud in the critical path.

    Every call sends ``num_ctx`` explicitly (`ask_config.num_ctx`): the window
    `/ask`'s prompt is fitted to (`prompt_budget`) is then the window the model
    runs at, not whatever Ollama's default happens to be."""

    def __init__(self, url: str, model: str, timeout: float = 600.0,
                 num_predict: int = 512, num_ctx: int = 4096):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.num_predict = num_predict
        self.num_ctx = num_ctx

    @classmethod
    def from_config(cls) -> "OllamaGenerator":
        from .ask_config import ask_settings

        return cls(settings.ollama_url, settings.llm_model,
                   timeout=settings.llm_timeout,
                   num_predict=settings.llm_num_predict,
                   num_ctx=ask_settings.num_ctx)

    def _call(self, prompt: str, what: str) -> tuple[object, dict]:
        """The parsed JSON answer and Ollama's response body; every failure a
        GenerationError (network, timeout, HTTP, bad JSON, a full window)."""
        payload = json.dumps({
            "model": self.model, "prompt": prompt, "stream": False, "format": "json",
            "options": {"num_predict": self.num_predict, "num_ctx": self.num_ctx},
        }).encode()
        req = urllib.request.Request(
            f"{self.url}/api/generate", data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read())
        except Exception as exc:  # network/timeout/HTTP/bad-JSON -> hard error
            raise GenerationError(f"ollama {what} failed: {exc}") from exc
        if not isinstance(body, dict):
            raise GenerationError(f"ollama {what} failed: response is not a JSON object")
        # Before the answer is parsed: an answer cut short by a full window
        # must say so, not surface as a JSON error.
        self._check_window(body, what)
        try:
            return json.loads(body["response"]), body
        except Exception as exc:
            raise GenerationError(f"ollama {what} failed: {exc}") from exc

    def _check_window(self, body: dict, what: str) -> None:
        """The backstop behind `prompt_budget`: a prompt Ollama evaluated past
        the room left for the answer was cut, or will be shifted
        while answering. Ollama counts only tokens it did not have cached, so
        this catches an estimate that was wrong, not every cut."""
        evaluated = body.get("prompt_eval_count")
        if isinstance(evaluated, int) and evaluated > self.num_ctx - self.num_predict:
            raise GenerationError(
                f"ollama {what}: the prompt was {evaluated} tokens, the window "
                f"{self.num_ctx} less {self.num_predict} for the answer; Ollama cuts "
                f"such a prompt silently, so this answer is refused")

    def generate(self, query: str, sources: list[Source]) -> Answer:
        parsed, _ = self._call(_prompt(query, sources), "generate")
        if not isinstance(parsed, dict):
            raise GenerationError("ollama generate failed: answer is not a JSON object")
        citations = parsed.get("citations") or []
        return Answer(
            text=str(parsed.get("answer", "")),
            citations=[str(c) for c in citations],
        )

    def summarise(self, text: str) -> str:
        parsed, _ = self._call(_summary_prompt(text), "summarise")
        if not isinstance(parsed, dict):
            raise GenerationError("ollama summarise failed: answer is not a JSON object")
        return str(parsed.get("samenvatting", "")).strip()

    def label(self, prompt: str) -> dict:
        parsed, _ = self._call(prompt, "label")
        if not isinstance(parsed, dict):
            raise GenerationError("ollama label failed: answer is not a JSON object")
        return parsed


class DeterministicGenerator:
    """Test double: echoes a fixed answer citing every given source id. No model,
    no network — proves the flow and the grounding guard without an LLM.

    `extra_citations` lets a test inject ids that are NOT among the sources, so the
    guard's drop-invented-citation behaviour is exercisable."""

    model = "deterministic"

    def __init__(self, extra_citations: list[str] | None = None):
        self.extra_citations = extra_citations or []

    def generate(self, query: str, sources: list[Source]) -> Answer:
        cited = [s.document_id for s in sources] + self.extra_citations
        return Answer(text=f"Antwoord op: {query}", citations=cited)

    def summarise(self, text: str) -> str:
        return f"Samenvatting van: {text[:40]}"

    def label(self, prompt: str) -> dict:
        """Een vast antwoord uit de TERMEN-regel van de prompt: herhaalbaar."""
        regel = next((r for r in prompt.splitlines() if r.startswith("TERMEN:")), "")
        termen = regel.removeprefix("TERMEN:").replace(",", " ").split()[:3]
        return {"label": " ".join(["Over"] + (termen or ["niets"])),
                "description": f"Vaste tekst uit {len(termen)} termen, geen model."}
