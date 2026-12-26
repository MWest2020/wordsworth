# Tasks: contextual-passages-and-rerank

## 1. Building blocks (default off)
- [ ] 1.1 `lexical.py`: BM25 in process over a pool, the index's two fields and
      boost, Dutch stopwords, no stemmer. Tests: ranking, n-gram recall on a
      compound, zero-score texts left out, determinism.
- [ ] 1.2 `passage_context.py`: prompts (document and passage), `parse` with
      `ContextError` on every bad answer, `OllamaContextWriter` (temperature 0,
      fixed seed), `FixedContextWriter` for tests. Test that the prompt holds
      document text only.
- [ ] 1.3 `rerank.py`: `Reranker` protocol, `HttpReranker` for llama.cpp's
      `/v1/rerank`, `RerankError` on a failure or a short answer, `clip`,
      `OverlapReranker` for tests.
- [ ] 1.4 `ask_sources.py`: passages of the stage-1 documents with their stored
      vectors (`PassageMismatch` on a count that differs), RRF of BM25 and
      cosine, optional rerank, grouped sources.

## 2. Wiring behind settings
- [ ] 2.1 Settings: `WORDSWORTH_ASK_SOURCES` (documents|passages, default
      documents), `WORDSWORTH_ASK_WIDTH` (20), `WORDSWORTH_RERANK` (off|on),
      `WORDSWORTH_RERANK_URL`, `WORDSWORTH_RERANK_CANDIDATES`,
      `WORDSWORTH_RERANK_MAX_WORDS`, `WORDSWORTH_RERANK_TIMEOUT`,
      `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` (0), `WORDSWORTH_PASSAGE_CONTEXT_MODEL`.
      An unknown value is an error, not a default.
- [ ] 2.2 `rag.ask` uses them; the default path is byte-for-byte today's.
- [ ] 2.3 `/ask` takes an optional `dossier`, resolved as for `/search`.
- [ ] 2.4 Tests: default path unchanged; passage sources grouped per document
      and at most k passages; rerank order used; failing reranker raises; a
      small scoped dossier read whole, a large one retrieved.

## 3. Evaluation
- [ ] 3.1 `woo_collection.build_from`: the collection from a file-name ->
      (id, length) mapping, so it can be built without a database.
- [ ] 3.2 `eval/context_cache.py`: the model work, cached per kind and
      resumable; the cost of every call recorded.
- [ ] 3.3 `eval/context_score.py` + `scripts/eval/woo_context_eval.py`: every
      configuration in one run, BM25 alone included; `recall@8`, `passage@8`,
      `stage1`, `words`, latency per stage.
- [ ] 3.4 Invented-terms share of the LLM contexts, and ten contexts read by
      hand.

## 4. Measurement (offline, 194 Woo documents, agent host)
- [ ] 4.1 Run and record every configuration per length third.
- [ ] 4.2 Rerank: candidates and words per candidate against latency.
- [ ] 4.3 Ingest cost per document (median, p95) for the document context and
      the sampled per-passage context; the backfill time for 200 documents.
- [ ] 4.4 Usable context for the small-dossier rule: tokens per second of
      prefill, characters per token on this corpus.
- [ ] 4.5 The verdict per criterion in the proposal, and what Mark decides.

## 5. Only if 4.5 says contexts are worth it (not in this change's first apply)
- [ ] 5.1 Storage for contexts with model and prompt version, deleted with the
      document's content.
- [ ] 5.2 Backfill writes contexts and contextual passage vectors.
- [ ] 5.3 A reranker service in the homelab (digest-pinned image, GGUF pinned
      by sha256) -- Mark's word first.
