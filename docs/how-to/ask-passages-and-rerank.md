---
status: current
last_reviewed: 2026-12-27
---

# `/ask` over passages, with a reranker (all off by default)

Change `contextual-passages-and-rerank`. Every switch below defaults to what
`/ask` did before the change. In production since 2026-12-27 (homelab#179):
`WORDSWORTH_ASK_SOURCES=passages` and `WORDSWORTH_LLM_NUM_CTX=4096`. Everything
else stays off on Mark's decision of 2026-12-26 (wordsworth #652): no
model-written contexts, no reranker on this CPU. Why: [lessons from contextual
retrieval](../explanation/lessons-contextual-retrieval.md).

## The switches

| setting | default | what it does |
|---|---|---|
| `WORDSWORTH_ASK_SOURCES` | `documents` | `passages`: the model reads the best `k` passages of the hybrid hits instead of `k` whole documents |
| `WORDSWORTH_ASK_WIDTH` | `20` | how many hybrid hits are cut into passages; each ten cost one read of passage vectors |
| `WORDSWORTH_RERANK` | `off` | `on`: a local cross-encoder orders the candidate passages; needs `passages` |
| `WORDSWORTH_RERANK_URL` | `http://reranker:8080` | the reranker service (`llama-server --reranking`) |
| `WORDSWORTH_RERANK_CANDIDATES` | `20` | how many fused passages the reranker reads |
| `WORDSWORTH_RERANK_MAX_WORDS` | `0` | words of each candidate it reads; `0` is all |
| `WORDSWORTH_RERANK_TIMEOUT` | `120` | seconds |
| `WORDSWORTH_ASK_WHOLE_DOSSIER_TOKENS` | `0` | `/ask` scoped to one dossier this small (estimated tokens) reads it whole |
| `WORDSWORTH_LLM_NUM_CTX` | `4096` | the generator's window, sent to Ollama as `num_ctx` on every call; `/ask`'s prompt is fitted to it |

An unknown value is an error at the first request, never the default: a typo
in a switch must not look like the switch is off. The same goes for a
combination that cannot work: `WORDSWORTH_RERANK=on` without passage sources,
and a whole-dossier budget past what the generator reads (the window less
the answer and the instructions), are refused rather than quietly ignored or
quietly truncated.

## The prompt fits the window (change `ask-fits-the-window`)

Ollama cuts a prompt longer than its window without an error and keeps the
end, so the instructions and the best sources are what go (#653). `/ask`
therefore sizes its prompt before the call (`prompt_budget.fit`): instructions
and question whole, then the sources by rank while they fit in
`WORDSWORTH_LLM_NUM_CTX` less `WORDSWORTH_LLM_NUM_PREDICT`; the first that does
not fit is cut at a word boundary (if at least 64 tokens of it fit), the rest
are dropped. The answer says what happened:

```json
"budget": {"num_ctx": 4096, "estimated_prompt_tokens": 3581, "sources_sent": 2,
           "sources_dropped": ["<id>", "<id>", "<id>"], "source_cut": "<id>"}
```

Sizes are estimated at 2.5 characters per token: de-identified text is denser
than plain text (a production prompt of 9,036 characters was 3,512 tokens,
2.57 per token, because of pseudonym tokens and figures), so the 2.9-3.1
measured on plain text would underestimate it.

A question too long to leave room for the answer and one source is a 422. If
Ollama reports a prompt past the window less the answer anyway (the estimate was wrong), the
request fails with a generation error rather than returning that answer. To
check nothing is cut, look for `truncating input prompt` with `keep=5` in the
Ollama pod log (`keep=1` lines are bge-m3 embeddings).

`/ask` requires a `dossier` (names, or `alle`), resolved as `/search`
resolves it; without it the answer is a 400 (change `ask-requires-dossier`).

## What has to be true before `passages` works

Every document among the hybrid hits needs its passage vectors in the index
(`wordsworth-backfill-passages`). A document without them, or with a different
number than its text splits into, fails the request with `PassageMismatch`:
ranking it by the passages that happen to line up would be a silent fallback.

## Running a reranker locally

The cross-encoder is `bge-reranker-v2-m3` (Apache-2.0) as a Q8_0 GGUF,
sha256 `a43c7c9b11a4c1517e5bf95151960e1621d1b72f7a493364b01e386cf1aaa1d3`,
served by llama.cpp's `llama-server` (MIT), which Ollama ships in
`lib/ollama/`:

```bash
llama-server -m bge-reranker-v2-m3-Q8_0.gguf --reranking \
  --host 127.0.0.1 --port 18091 -t 2 -c 8192 -b 8192 -ub 8192
export WORDSWORTH_RERANK_URL=http://127.0.0.1:18091
```

On CPU it reads about 40 tokens a second (measured on the agent host), so the
cost of one question is roughly `candidates x (words x 1.7 + 20) / 40`
seconds. That is why the candidates and the words per candidate are settings.

## Contexts

`passage_context.py` writes a one-to-two sentence context per document (or per
passage) with a local model, from the document's own de-identified text only,
and strips pseudonym tokens from the answer afterwards. It is used by the
evaluation; production does not store or use contexts, and by decision will
not use them for ranking (spec `contextual-passages`).
