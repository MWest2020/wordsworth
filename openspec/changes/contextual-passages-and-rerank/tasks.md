# Tasks: contextual-passages-and-rerank

## 1. Building blocks (default off)
- [x] 1.1 `lexical.py`: BM25 in process over a pool, the index's two fields and
      boost, Dutch stopwords, no stemmer. Tests: ranking, n-gram recall on a
      compound, zero-score texts left out, determinism.
- [x] 1.2 `passage_context.py`: prompts (document and passage), `parse` with
      `ContextError` on every bad answer and `summaries.clean` after generation
      (tokens and bare ids out), `OllamaContextWriter` (temperature 0, fixed
      seed), `FixedContextWriter` for tests. Test that the prompt holds
      document text only.
- [x] 1.3 `rerank.py`: `Reranker` protocol, `HttpReranker` for llama.cpp's
      `/v1/rerank`, `RerankError` on a failure or a short answer, `clip`,
      `OverlapReranker` for tests.
- [x] 1.4 `ask_sources.py`: passages of the stage-1 documents with their stored
      vectors (`PassageMismatch` on a count that differs), RRF of BM25 and
      cosine, optional rerank, grouped sources.

## 2. Wiring behind settings
- [x] 2.1 Settings: `WORDSWORTH_ASK_SOURCES` (documents|passages, default
      documents), `WORDSWORTH_ASK_WIDTH` (20), `WORDSWORTH_RERANK` (off|on),
      `WORDSWORTH_RERANK_URL`, `WORDSWORTH_RERANK_CANDIDATES`,
      `WORDSWORTH_RERANK_MAX_WORDS`, `WORDSWORTH_RERANK_TIMEOUT`,
      `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` (0), `WORDSWORTH_PASSAGE_CONTEXT_MODEL`,
      in `ask_config.py` (not `config.py`, which is long already). An unknown
      value is an error, not a default; rerank without passage sources and a
      dossier budget past the generator's window are refused.
- [x] 2.2 `rag.ask` uses them; the default path is byte-for-byte today's.
- [x] 2.3 `/ask` takes an optional `dossier`, resolved as for `/search`.
- [x] 2.4 Tests: default path unchanged; passage sources grouped per document
      and at most k passages; rerank order used; failing reranker raises; a
      small scoped dossier read whole, a large one retrieved.

## 3. Evaluation
- [x] 3.1 `woo_collection.build_from`: the collection from a file-name ->
      (id, length) mapping, so it can be built without a database.
- [x] 3.2 `eval/context_cache.py`: the model work, cached per kind and
      resumable; the cost of every call recorded.
- [x] 3.3 `eval/context_score.py` + `scripts/eval/woo_context_eval.py`: every
      configuration in one run, BM25 alone included; `recall@8`, `passage@8`,
      `stage1`, `words`, latency per stage.
- [x] 3.4 Invented-terms share of the LLM contexts, and ten contexts read by
      hand.

      Read by hand 2026-12-26: ten document contexts (every fourth of the first
      44, llama3.2:3b, prompt `ctx-v1`), each against the first 1,200
      characters of its document. **Six of ten state something the document
      does not support:** the addressee of a decision letter named as its
      issuer; a nature area called a municipality; "gemeente Gelderland" for
      the province, three times; who asks whom reversed in an e-mail; a
      chat message given a sender role it does not state. Four are right. The
      recurring error matters for keyword search: "gemeente" is added to
      documents of the province. Criterion 6 of the proposal (at most 1 in 10)
      is not met by this model and prompt. No name from the documents is
      recorded here (design.md, Decision 3).

## 4. Measurement (offline, 194 Woo documents, agent host)
- [x] 4.0 The real artefact over HTTP, from outside: `create_app` under
      uvicorn on the agent host with 12 Woo documents and their real bge-m3
      passage vectors, the real Ollama embedder and the real cross-encoder
      (`llama-server`, 2 threads), the generator the deterministic double;
      `WORDSWORTH_ASK_SOURCES=passages`, `WORDSWORTH_RERANK=on`, 12 candidates
      of 60 words. `curl /ask?q=hydrologie effectbepaling Bekendelle&k=3`:
      200 in 37 s, both cited documents the Bekendelle studies. With the
      reranker stopped, the same request is a 500 with `RerankError` in the
      log and no answer. (A 503 would tell a reader "the service is down"
      better than a 500; a follow-up, not this change.)
- [x] 4.1 Run and record every configuration per length third.

      Measured 2026-12-26 on the agent host (`woo_context_eval.py score`, 194
      documents, 116 known-item queries of which 90 single-document ones split
      26 / 30 / 34 into short / middle / long, 7 decision queries; stage 1
      width 20, passages fused 150 deep, 8 to the model). `recall@8` for every
      configuration; for passage configurations also `passage@8` (a passage of
      the right document is among the 8 the model reads) and `stage1` (the
      ceiling). `window@8` for whole-document configurations is the estimate
      of task 4.6.

      | configuration | short | middle | long | all known-item | decision |
      |---|---|---|---|---|---|
      | BM25 alone (reference), recall@8 | 0.731 | 0.933 | 0.882 | 0.841 | 0.542 |
      | production (RRF, document kNN), recall@8 | 0.731 | 0.933 | 0.824 | 0.827 | 0.577 |
      | candidate 2a (RRF, passage kNN), recall@8 | 0.731 | 0.900 | 0.853 | 0.827 | 0.587 |
      | passages, no context, passage@8 | 0.731 | 0.833 | 0.824 | 0.795 | 0.507 |
      | passages, extractive summary as context, passage@8 | **0.808** | 0.833 | **0.853** | **0.820** | 0.511 |
      | passages, LLM context in BM25, passage@8 | 0.731 | 0.833 | 0.824 | 0.795 | 0.503 |
      | passages, no context, rerank 10 x 40 words, passage@8 | 0.731 | 0.833 | 0.794 | 0.784 | 0.439 |
      | stage-1 ceiling (20 documents) | 0.846 | 0.933 | 0.912 | 0.884 | 0.763 |

      recall@8 of the passage configurations (documents by best passage):
      no context 0.731 / 0.900 / 0.853, extractive 0.808 / 0.867 / 0.853, LLM
      0.769 / 0.867 / 0.853, rerank 10 x 40 0.731 / 0.900 / 0.824.

      Sources: about 1,460 words for 8 passages against about 6,400 words for
      8 whole documents (production). Passages come from 5-6 documents on
      average, so no flooding by one long document. The passage stage takes
      0.23 s median, 0.6 s p95, in process.

      **In this harness the production ranking is almost as good as BM25**
      (0.731 / 0.933 / 0.824): the gap measured on the real index in October
      (0.355 / 0.400 for middle / long) does not show with 194 documents and
      no other dossiers. The harness can tell configurations apart, but it
      cannot reproduce the problem the change set out to fix; that needs the
      production index (read-only) or a pool with the other dossiers' texts.
- [x] 4.2 Rerank: candidates and words per candidate against latency.

      10 candidates of 40 words (bge-reranker-v2-m3 Q8_0, 2 threads, the host
      shared with other work): 14.0 s median, 16.3 s p95 per question -- inside
      the 15 s / 30 s budget -- and no better than without it (passage@8
      0.731 / 0.833 / 0.794 against 0.731 / 0.833 / 0.824; decision 0.439
      against 0.507). Reranking 10 candidates to keep 8 barely reorders; a
      wider set costs latency linearly (about 1.4 s per candidate of 40 words).
      30 candidates: see 4.2b.
- [x] 4.3 Ingest cost per document (median, p95) for the document context and
      the sampled per-passage context; the backfill time for 200 documents.

      llama3.2:3b, 2 threads, on a host at load 4-18 from other work:
      document context 57 s median, 184 s p95 (194 documents, 0 failures; 29-45
      s when the host was quiet); per-passage context 102 s median, 155 s p95
      (12 sampled). Backfill: the 194 documents took 3.7 hours of model time
      for document contexts (mean 69 s); the production corpus (415 documents)
      is 8.0 hours at that mean, 6.6 at the median, about 3.5 on a quiet host --
      on the edge of the 8-hour criterion. Per-passage contexts
      for this corpus' 1,066 passages are about 30 hours, for production's
      about 2.5 days: outside it. Embedding: bge-m3 16 s median per document's
      passages, 11.5 s median per whole document (125 s p95, cut to 4,096
      tokens).
- [x] 4.4 Usable context for the small-dossier rule: tokens per second of
      prefill, characters per token on this corpus.

      Prefill 6-8 tokens/s, generation 0.7-2.3 tokens/s (llama3.2:3b, 2-4
      threads, agent host); 2.9 characters per token on one 5,444-character
      prompt. So the usable context is bounded by the window (4,096 tokens less
      the answer and the instructions, about 3,280), and at 6-8 tokens/s a full
      window is 7-9 minutes of prefill before the first word. A dossier "small
      enough to read whole" is therefore about 9,000 characters -- a few short
      letters. Built and tested, not measured on recall: the Woo collection has
      no dossier that small with a known answer.
## 5. Only if 4.5 says contexts are worth it (not in this change's first apply)
- [ ] 5.1 Storage for contexts with model and prompt version, deleted with the
      document's content.
- [ ] 5.2 Backfill writes contexts and contextual passage vectors.
- [ ] 5.3 A reranker service in the homelab (digest-pinned image, GGUF pinned
      by sha256) -- Mark's word first.
