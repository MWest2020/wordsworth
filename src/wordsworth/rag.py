"""RAG flow: retrieve (deterministic) -> generate (local LLM) -> verify.

The rule is 'LLM advises, deterministic decides': hybrid retrieval chooses the
sources, the LLM only phrases an answer over them, and a deterministic guard
verifies every citation against the retrieved set. Citations the model invented
are dropped; an answer with no surviving citation is reported as ungrounded,
never returned as fabricated prose."""
from __future__ import annotations

from . import prompt_budget
from .ask_config import ask_settings
from .config import settings
from .embedder import Embedder
from .generator import Answer, Generator
from .rag_sources import sources as choose_sources
from .rerank import Reranker
from .search_index import SearchIndex

NO_GROUNDED_ANSWER = "Geen onderbouwd antwoord: de bronnen dekken deze vraag niet."


def ask(
    query: str,
    index: SearchIndex,
    embedder: Embedder,
    generator: Generator,
    k: int = 5,
    only: list[str] | None = None,
    reranker: Reranker | None = None,
) -> Answer:
    # ``only``: the dossier scope, None for every dossier (`dossier=alle`). Which
    # sources, and how they are chosen, is `rag_sources` (all off by default).
    # The window of the generator that will answer (an OllamaGenerator built
    # by hand may differ from the settings). A question that cannot fit is
    # refused before anything is retrieved.
    own_ctx, own_predict = (getattr(generator, "num_ctx", None),
                            getattr(generator, "num_predict", None))
    num_ctx = ask_settings.num_ctx if own_ctx is None else own_ctx
    num_predict = settings.llm_num_predict if own_predict is None else own_predict
    prompt_budget.check_question(query, num_ctx, num_predict)
    sources = choose_sources(query, index, embedder, k, only=only, reranker=reranker)
    # Sized to the model's window before the call: Ollama would cut an
    # over-long prompt silently, from the front (#653). What is dropped is
    # reported, and only what was sent can be cited.
    fitted = prompt_budget.fit(query, sources, num_ctx, num_predict)
    retrieved_ids = {s.document_id for s in fitted.sources}

    answer = generator.generate(query, fitted.sources)

    # Grounding guard: keep only citations that are in the retrieved set. Empty
    # surviving set -> ungrounded result, never the model's (possibly fabricated)
    # prose. De-dupe while preserving order.
    verified: list[str] = []
    for cid in answer.citations:
        if cid in retrieved_ids and cid not in verified:
            verified.append(cid)

    if not verified:
        return Answer(text=NO_GROUNDED_ANSWER, citations=[], budget=fitted.report())
    return Answer(text=answer.text, citations=verified, budget=fitted.report())
