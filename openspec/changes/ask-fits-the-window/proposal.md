# Proposal: ask-fits-the-window

## Why

`/ask` hands the local model its instructions, then the sources by rank, then
the question. Nothing sized that prompt, and no `num_ctx` was sent, so the
model ran at Ollama's default window of 4,096 tokens. Ollama cuts a prompt
past its window **without an error and keeps the end** (wordsworth #653).
Checked on the cluster's Ollama 0.6.8 on 2026-12-26: a 4,187-token prompt was
answered with HTTP 200 and `prompt_eval_count` 4096, the log said
`truncating input prompt limit=4096 prompt=4187 keep=5 new=4096`, and the
instruction at the top of the prompt was no longer followed (it was in the
control prompt that fit).

So for an over-long `/ask` the parts that go are the instruction to answer
only from the sources and in JSON, and the best-ranked sources. Estimated on
the Woo collection: with whole documents at the default `k` = 5 the right
document reaches the model for 13% of the known items (change
`contextual-passages-and-rerank`, task 4.6). The caller sees a normal answer.

Whatever the sources are -- documents or passages -- `/ask` must not exceed the
model's window silently.

## What Changes

- **The window is explicit.** `WORDSWORTH_LLM_NUM_CTX` (default 4096, what the
  cluster runs today, so nothing reloads) is sent as `num_ctx` on every
  Ollama generate call (answer, summary, topic label).
- **The prompt is fitted before the call** (`prompt_budget.fit`): the
  instructions and the question go in whole; sources go in by rank, whole,
  while they fit in the window less `WORDSWORTH_LLM_NUM_PREDICT` for the
  answer; the first source that does not fit is cut at a word boundary if at
  least 64 tokens of it fit, and every source after it is dropped (a smaller,
  lower-ranked source never takes its place). Sizes are estimated at 2.8
  characters per token (measured 2.9-3.1), erring towards "too big".
- **Loud when it cannot fit.** A question that leaves no room for the answer or
  for any source is refused with **422** and a message, before the model is
  called. After the call, a `prompt_eval_count` at or past the window less the
  answer is a `GenerationError` (the estimate was wrong; the answer is refused,
  not returned).
- **Reported, not hidden.** `/ask` returns `budget`: the window, the estimated
  prompt size, how many sources were sent, which were dropped and which one
  was cut. Only sources that were sent can be cited.
- The whole-dossier budget check and the evaluation's window estimate read the
  same setting instead of a constant.

## Capabilities

### Modified Capabilities

- `rag`: the sources sent are the retrieved ones in rank order as far as they
  fit the model's window; the prompt never exceeds it; what was left out is
  reported.

## Impact

- Code: new `prompt_budget.py`; `generator.py` (one request helper, `num_ctx`,
  the post-check), `rag.py`, `/ask` in `api.py` (422, `budget`),
  `ask_config.py` (`num_ctx`), `rag_sources.py` and `eval/context_metrics.py`
  (the setting instead of a constant).
- API: `/ask` gains a `budget` field (additive) and a 422 for a question too
  long for the window.
- Production: with today's settings (whole documents, `k` = 5) most answers
  will now report dropped or cut sources -- which is what already happened,
  silently. Passage sources (`WORDSWORTH_ASK_SOURCES=passages`) usually fit
  whole at `k` = 5. No reload of the model: 4096 is today's window.
- Rollback: revert the image digest; there is no data change.
