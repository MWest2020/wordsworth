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
      30 candidates of 40 words, on the 34 long-third known items only (the
      third reranking is meant to help, and a full run was 3 hours on this
      host): passage@8 0.765 against 0.824 without a reranker and 0.794 with
      10 candidates -- wider is worse -- at 69 s median, 168 s p95 on a host at
      load 10-13. Reading only the first 40 words of a candidate is part of
      it (a title word later in the passage is not seen); reading whole
      passages costs about 8.5 s each, so 30 would be over 4 minutes a
      question. On this CPU the cross-encoder does not pay for itself.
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
- [x] 4.7 The LLM context in both halves (BM25 and the passage embedding),
      the study's own shape at document level: every passage of the 194
      documents re-embedded with its document's context in front (1,066
      embeddings). passage@8 at k = 8: 0.731 / 0.833 / 0.853, all known items
      0.791, decision 0.501 -- against bare passages 0.731 / 0.833 / 0.824,
      0.795, 0.507. At k = 5: 0.731 / 0.800 / 0.735 against 0.731 / 0.833 /
      0.794. Up 0.03 in the long third at k = 8, down at k = 5 and on the
      decision queries: no gain that holds. The context also concentrates the
      sources on fewer documents (4.2 against 5.2 per answer in the long
      third), the first sign of the flooding that ended passage kNN in October.
- [x] 4.6 What actually reaches the model: the window estimate (`window@8`,
      `eval/context_metrics.in_window`). Ollama cuts a prompt past its window
      by keeping its *end*: checked on the agent host (Ollama 0.32, `num_ctx`
      256, a 700-token prompt evaluated as 130 tokens, its first sentence gone).
      So with whole documents the instructions and the best-ranked sources go
      first. Estimated per query: the relevant document counts when its `[id]`
      line survives a window of 4,096 tokens less the answer (512) and the
      question, at 2.8 characters per token. Not checked on the cluster's
      Ollama 0.6.8 (wordsworth #653).

      | sources | k | short | middle | long | all | decision | words |
      |---|---|---|---|---|---|---|---|
      | whole documents, production ranking | 8 | 0.000 | 0.067 | 0.029 | 0.034 | 0.140 | 6,381 |
      | passages, no context | 8 | 0.308 | 0.133 | 0.206 | 0.259 | 0.314 | 1,466 |
      | whole documents, production ranking | 5 | 0.115 | 0.167 | 0.029 | 0.134 | 0.046 | 3,704 |
      | passages, no context | 5 | **0.731** | **0.833** | **0.794** | **0.782** | 0.404 | 912 |
      | passages, extractive context | 5 | 0.731 | 0.833 | 0.794 | 0.784 | 0.398 | 909 |
      | passages, LLM context in BM25 | 5 | 0.731 | 0.833 | 0.794 | 0.782 | 0.398 | 907 |

      At `/ask`'s default k = 5, five passages (about 900 words) fit and five
      whole documents (about 3,700 words) do not: by this estimate the right
      document reaches the model for 78% of the known items with passages and
      13% with whole documents. Eight passages (about 1,470 words) no longer
      fit either. This, not the contexts or the reranker, is the finding of
      this change.
- [x] 4.5 The verdict per criterion in the proposal, and what Mark decides.

      1. Middle and long thirds at least BM25's Recall@8 (0.933 / 0.882):
         **not met** by any passage configuration (passage@8 at best 0.833 /
         0.853), held back by the 20-document stage 1 (ceiling 0.933 / 0.912).
         Read with 4.6: BM25's whole documents reach the model for 0.10 /
         0.09 of these at k = 5.
      2. Short third at least 0.70 and within 0.05 of production: **met**
         (0.731 bare, 0.808 extractive).
      3. Decision queries not below production's Recall@8 (0.577): **met** by
         bare and extractive passages (0.577), **not** by LLM context (0.563).
      4. Rerank latency at most 15 s median / 30 s p95: **met** at 10
         candidates of 40 words (14.0 / 16.3 s), with no gain in recall.
      5. Ingest cost: document contexts **on the edge** (8.0 h for 415
         documents at the mean under load, 3.5 h quiet); per-passage contexts
         **not met** (about 2.5 days).
      6. Contexts that are true: **not met** (6 of 10 wrong).

      So: LLM contexts are not worth building (no recall gain in either half,
      4.7; wrong 6 times in 10; a model in the keyword match); the zero-model extractive context is
      the only variant with a gain (short third 0.731 -> 0.808 at k = 8, none
      at k = 5) and costs nothing; the cross-encoder does not pay for itself on
      this CPU. Passage sources themselves are the change worth having,
      because of what fits the window (4.6). Questions for Mark: wordsworth #652.

## 5. Not built: decided by Mark on 2026-12-26 (wordsworth #652)
- [x] 5.1 Storage for contexts: **not built.** Model-written contexts are not
      used for ranking (no gain measured, 6 of 10 wrong); the spec now says so.
- [x] 5.2 Backfill of contexts and contextual passage vectors: **not built**,
      for the same reason.
- [x] 5.3 A reranker service in the homelab: **not deployed.** On this CPU the
      cross-encoder costs about 14 s a question for no gain; `WORDSWORTH_RERANK`
      stays off and its code stays behind the switch for a measurement on
      other hardware.

## Follow-ups, tracked outside this change (no tasks of its own)
- Passage sources on in production (`WORDSWORTH_ASK_SOURCES=passages`),
  after the truncation was checked on the cluster's Ollama 0.6.8 (#653):
  a homelab digest bump plus one environment variable, recorded there.
- `/ask` fitted to the model's window, never cut silently: change
  `ask-fits-the-window` (#653).
- `/ask` requires a dossier scope like `/search`: change
  `ask-requires-dossier`.
- Lessons: `docs/explanation/lessons-contextual-retrieval.md`.
