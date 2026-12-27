# Tasks: ask-fits-the-window

## 1. Build
- [x] 1.1 `ask_config.num_ctx` (`WORDSWORTH_LLM_NUM_CTX`, default 4096, at least
      256).
- [x] 1.2 `prompt_budget.fit`: instructions and question whole, sources by rank,
      the first that does not fit cut (at least `MIN_CUT` tokens) or dropped,
      the rest dropped; `PromptTooLong` when the question leaves no room for
      the answer or for any source.
- [x] 1.3 `OllamaGenerator` sends `num_ctx` on every call (one request helper)
      and refuses an answer whose `prompt_eval_count` is past the window less
      the answer.
- [x] 1.4 `rag.ask` fits the sources before generating; citations checked
      against the sources sent; `Answer.budget` carries `Fit.report()`.
- [x] 1.5 `/ask` returns `budget`; `PromptTooLong` is a 422.
- [x] 1.6 `rag_sources._check` and `eval/context_metrics.in_window` read the
      setting.

## 2. Tests
- [x] 2.1 Sources that fit go whole, in order; the first that does not fit is
      cut at a word boundary and the rest dropped, never replaced by a smaller
      lower-ranked one.
- [x] 2.2 The estimated prompt is within the window less the answer for
      several windows.
- [x] 2.3 A question too long, and a question leaving no room for a source,
      raise `PromptTooLong`; `/ask` answers 422.
- [x] 2.4 `rag.ask` reports dropped sources and only sent sources survive the
      citation guard.
- [x] 2.5 `num_ctx` is in every Ollama request; a `prompt_eval_count` at the
      window (4096 of 4096) is a `GenerationError`.

## 3. Verify
- [x] 3.1 In production after the digest bump: one `/ask` with passage sources
      and one with a long question; `budget` in the answer, no
      `truncating input prompt` line for llama3.2 in the Ollama pod log.

      Verified 2026-12-27 (homelab#179, then #180): the pilot's known question
      3 in dossier `Gooise Meren Woo-publicatie 2022` returned 200 with
      `budget` = 5 passages sent, none dropped or cut, estimated 3,371 tokens;
      Ollama evaluated 3,512 (inside 3,584), and no `truncating input prompt`
      line appeared in either Ollama pod in the hour after. The estimate was
      below the real count, so the ratio went to 2.5 (#657). A 140-sentence
      question: 422 "the question is too long for the model's window" in
      0.1 s, no model call.

      What the model saw and said for question 3 (read-only replay in the API
      pod, the same code path without the HTTP layer): sources 5 passages of
      200 words from 5 documents, the expected document `fdcd3183` fifth;
      9,036 characters (2.57 per token as evaluated); Ollama answered a row of
      `[LOCATION:...]` tokens with figures and no citations, so `/ask` returned
      the ungrounded answer -- the province names of that table are
      pseudonymised as locations. 349 s through the API, 344 s in the replay.
