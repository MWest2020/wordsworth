---
status: current
last_reviewed: 2026-12-27
---

# Lessons: contextual retrieval on a local CPU, and what reaches the model

In December 2026 wordsworth tried Anthropic's contextual-retrieval recipe
(change `contextual-passages-and-rerank`, PR #651) to make `/ask` answer from
the right documents. The recipe did not pay off here. Something else did: a
measurement of what the model actually reads showed that most of `/ask`'s
prompt was being cut off silently. This page records what was tried, the
numbers, why it failed here, and the rule we took from it. Mark accepted every
recommendation on 2026-12-26 ("Alles advies goed", wordsworth #652).

## What was tried

Anthropic's study (2024, English corpora, a large cloud model, a cloud
reranker) names three steps that each lowered the share of right chunks
missing from the top 20, plus one rule:

1. **A context per chunk**: one or two model-written sentences that situate
   the chunk in its document, put in front of it for the keyword match and the
   embedding. wordsworth measured a context per *document* (prepended to each
   of its passages) for recall, and timed per-passage contexts on a sample.
2. **Keyword and meaning together**: BM25 plus vectors, fused. wordsworth
   already did this (RRF).
3. **Retrieve wide, rerank**: take many candidates, reorder them with a
   cross-encoder, give the top ones to the model.
4. **A small set goes in whole**: below about 200,000 tokens, skip retrieval.

wordsworth ran each step with local models on CPU: `llama3.2:3b` writing the
contexts, `bge-reranker-v2-m3` (Q8_0, llama.cpp, 2 threads) reranking,
`bge-m3` embedding. Everything was measured offline on the Woo collection: 194
documents, 116 known-item questions (90 single-document ones split 26 / 30 / 34
into short / middle / long thirds) and 7 decision questions. Full tables are in
the archived change's `tasks.md` (section 4).

## The numbers

Retrieval, by length third (short / middle / long), 8 sources, before the
model's window is taken into account: Recall@8 for whole documents,
passage@8 (a passage of the right document among the 8) for passages:

| configuration | short | middle | long | cost |
|---|---|---|---|---|
| BM25 alone (reference), Recall@8 | 0.731 | 0.933 | 0.882 | - |
| production ranking, Recall@8 | 0.731 | 0.933 | 0.824 | - |
| passages, no context | 0.731 | 0.833 | 0.824 | 0.23 s |
| passages + LLM context in BM25 | 0.731 | 0.833 | 0.824 | 57 s per document to write |
| passages + LLM context in BM25 and embedding | 0.731 | 0.833 | 0.853 | same, plus re-embedding |
| passages + extractive summary as context (no model) | 0.808 | 0.833 | 0.853 | free |
| passages + rerank, 10 candidates x 40 words | 0.731 | 0.833 | 0.794 | 14 s per question |
| passages + rerank, 30 candidates x 40 words (long third) | - | - | 0.765 | 69 s median |

None of the passage configurations met the first success criterion (at least
BM25's Recall@8 in the middle and long thirds); the 20-document first stage
caps them (ceiling 0.933 / 0.912).

## Why contexts failed here

- **The small model writes wrong contexts.** Ten contexts read by hand against
  their documents: six stated something the document does not support -- the
  addressee of a decision letter named as its issuer, a nature area called a
  municipality, "gemeente Gelderland" for the province three times, who asks
  whom reversed. The criterion was at most 1 in 10. A wrong context is worse
  than none in a keyword index: "gemeente" was added to documents of the
  province, so they now match the wrong questions.
- **No recall gain.** In BM25 alone: identical to bare passages on the known
  items, and slightly lower on the decision questions (0.503 against 0.507). In both halves
  (the study's own shape): +0.03 in the long third at 8 sources, lower at 5 and
  on the decision questions, and the sources concentrated on fewer documents
  (4.2 against 5.2 per answer in the long third), the first sign of the flooding that ended
  passage kNN in October.
- **It is expensive on CPU.** On the agent host, 57 s median per document (184 s p95) for a
  document context on 2 threads; the 415-document production corpus is 3.5-8
  hours. Per-passage contexts would be about 2.5 days.
- **A model's words would sit inside the evidence.** The rule in this repo is
  that the LLM advises and the deterministic part decides. A context is advice
  that ends up in the keyword match. Mark's decision: model-written contexts
  are not used for ranking (spec `contextual-passages`).

The only variant with a gain needed no model: the document's own extractive
summary as context (short third 0.731 -> 0.808 at 8 sources, no gain at 5).

## Why the reranker failed here

- **Reranking 10 to keep 8 barely reorders**, and a wider set costs latency
  linearly: about 1.4 s per 40-word candidate on 2 threads. 30 candidates, on the
  34 long-third known items, were *worse* (0.765 against 0.824 without) at
  69 s median, 168 s p95 (host at load 10-13).
- **Reading only 40 words per candidate** is part of why: a title word later in
  the passage is not seen. Reading whole passages costs about 8.5 s each.
- So on this CPU (2 threads of the agent host; the cluster's Ollama pods
  have 2 CPUs too) the cross-encoder does not pay for itself. The switch
  (`WORDSWORTH_RERANK`) stays, off, for a measurement on other hardware.

## The finding that mattered: the model did not read most of the prompt

`/ask` handed the model its instructions, then the whole text of its top `k`
documents, then the question. Nobody had measured how much of that the model
read. `OllamaGenerator` sent no `num_ctx`, so Ollama used its default: 4,096
tokens. The top 5 Woo documents are about 3,700 words; the top 8 about 6,400.

**Ollama cuts an over-long prompt without an error, and keeps the end**
(wordsworth #653). Checked on the cluster's Ollama 0.6.8 on 2026-12-26 with a
prompt that opens with an instruction ("begin your answer with BANAAN"):

- 644 tokens (fits): the answer starts with BANAAN.
- 4,187 tokens: HTTP 200, `prompt_eval_count` 4096, the answer does not start
  with BANAAN, and the only trace is a WARN line in the Ollama pod log:
  `msg="truncating input prompt" limit=4096 prompt=4187 keep=5 new=4096`.

Ollama keeps the first 5 tokens (the chat template's start) and the tail. In
`/ask` the part that goes is exactly the part that matters: the instruction to
answer only from the sources and in JSON, and the best-ranked sources. By the
offline estimate, at `/ask`'s default of 5 sources the right document reached
the model for **13%** of the known items with whole documents and **78%** with
passages (about 900 words). Eight passages (about 1,470 words) no longer fit
either.

So the gain worth having came from none of the three steps. It came from
handing the model less text, and checking that it fits.

## What changed because of it

- **Passage sources in production** (`WORDSWORTH_ASK_SOURCES=passages`,
  homelab#179, 2026-12-27; the dossier rule and the ratio fix in homelab#180).
- **`/ask` fits the prompt to the window** (change `ask-fits-the-window`,
  wordsworth #655): `num_ctx` is sent on every call; instructions and question
  go in whole, sources by rank while they fit, the first that does not fit is
  cut (or dropped when too little room is left), the rest dropped, and the
  answer reports it (`budget`). A question that
  cannot fit is a 422; a prompt Ollama reports past the window less the answer
  is a hard error.
- **`/ask` requires a dossier**, like `/search` (change `ask-requires-dossier`,
  #656).
- Contexts: storage and use for ranking were not built; only the writer used
  by the offline evaluation remains. The reranker stays behind
  `WORDSWORTH_RERANK` (default off) for a measurement on other hardware.

## The first production answer, measured at the last hop

The pilot's known question 3 ("Hoe zijn de 97.000 opvangplekken volgens de
verdeelsleutel over de provincies verdeeld?", dossier `Gooise Meren
Woo-publicatie 2022`; questions from the [pilot
report](pilot-report-gooise-meren-2022.md)) after the deploy, 2026-12-26 23:10
UTC:

- Five passages of 200 words from five documents went to the model, the
  expected document among them (fifth); nothing was dropped or cut.
- Ollama evaluated **3,512 tokens**, inside the 3,584 left after the answer:
  no truncation. Our estimate was **3,371** -- *below* what the model read.
  De-identified text is denser than plain text (2.57 characters per token
  against 2.9-3.1): pseudonym tokens like `[LOCATION:c3098247]` and figures.
  The ratio went from 2.8 to 2.5 the same night (#657, deployed in
  homelab#180), with this prompt's length and evaluated count as a test
  (`tests/test_prompt_budget_ratio.py`). The estimate was made to err towards "too big"; on the real artefact
  it erred the other way, and only reading `prompt_eval_count` showed it.
- The answer was ungrounded: the model wrote a row of `[LOCATION:…]` tokens
  with figures and cited nothing, so the grounding guard returned the
  ungrounded answer (`rag.NO_GROUNDED_ANSWER`). The province names in that table are pseudonymised as
  locations, so the question cannot be answered from de-identified text by
  any model. Getting the right text to the model is necessary, not sufficient.
- 344-349 s for one answer on a 2-CPU pod: the prompt prefill dominates.

After `public-names-are-not-pii` (wordsworth #660, homelab#182, 2026-12-28
23:37 CET; Mark: "namen provincies, steden en overheden zijn nooit PII"), the
same question again, 2026-12-29 00:10 CET, with the expected document
re-anonymised:

- The expected document's table is a column of the **25 safety regions**
  (2,000 places each), not of the provinces. Its stored text went from 25
  `LOCATION` tokens to 4 (`reprocess_counts`: before 25, after 4, removed 21,
  added 0); `PERSON` counts in the other re-anonymised documents did not
  change. The four left are names the list does not hold or OCR broke
  (`Midden- en West-Brabant` split over a line).
- What reached the model (read-only replay of the source choice): four
  passages, the expected document first, now with `Groningen Fryslan Drenthe
  ... Twente ... Kennemerland ... Haaglanden ...` readable.
- The answer: `Geen duidelijke informatie`, citing the expected document and
  `f7a104e2` (685 s, under load from the re-anonymisation run). Before the
  change (2026-12-28 20:55 CET): "verdeeld over verschillende provincies, zie
  bijlage:", citing the expected document. Neither answers the question.
- So the names now reach the model, and the 3B model still does not read a
  column of 25 names followed by a column of 25 figures as a table. That is the
  next limit: the table's shape after text extraction, and the model.
- The other known questions, same night (answers of a 3B model at default
  temperature vary between runs, so one run each says little):

  | # | before (28 Dec 20:55) | after (29 Dec 00:30-01:10) |
  | --- | --- | --- |
  | 1 | no grounded answer | "Minimaal 46% gerealiseerd", citing `81186025` (expected `f7a104e2`, first in search) |
  | 2 | no grounded answer | the letters to the neighbourhood and when the press release goes out, citing `07dcade1` (expected `ff52c6c4`, second in search) |
  | 3 | "zie bijlage", citing the expected document | "Geen duidelijke informatie", citing the expected document |
  | 4 | the single token `[LOCATION:db6d234d]`, citing `ff40e3c3` | no grounded answer |
  | 5 | no grounded answer | no grounded answer |

  Search did not change: each expected document is still first or second.
  Over the 38 documents these questions retrieve (Job
  `wordsworth-reprocess-public-names-a`, 38 re-anonymised, 0 failed, 14,129 s):
  `LOCATION` 1,712 -> 1,613 tokens, `ORGANIZATION` 1,435 -> 1,393, `PERSON`
  491 -> 489 (both in one document, where the detector had typed `Minister
  van Binnenlandse Zaken en Koninkrijksrelaties` as a person: a role with a
  body), every other type unchanged. Most place names stay tokens because the
  guard only frees a town in a context known to be about a place; that is
  the cost of not leaving a surname readable.

Known question 5 ("Wat adviseerde de omgevingsdienst over het milieukader
..."), after homelab#180 (with the ratio fix): five passages, the expected document second among
them, estimated 3,418 tokens, nothing cut; 200 in 303 s with two verified
citations -- but neither is the expected document, and the "answer" is the
opening of an advice letter copied from a source rather than the advice. The
3B model reads what it is given now; it does not yet answer well from it.
That is the next limit, and it is the model's, not retrieval's.

## The rule: measure what reaches the model

The offline harness measured retrieval carefully -- Recall@8 per third, BM25 as
the reference. It answered "did retrieval find the document?". The question that mattered was
"did the model read it?", and between the two sat a silent truncation that
undid most of retrieval's work.

- **Measure at the last hop.** For `/ask` that is the prompt the model
  evaluated, not the list of hits. `prompt_eval_count` is in every Ollama
  response; read it. Here it first confirmed that Ollama cuts at the window
  without an error (which, with the offline estimate, showed most of a
  whole-document prompt was lost), and then that our own estimate of a
  production prompt was low (3,371 against 3,512).
- **Size what you send to a model, and set its window explicitly.** A default
  you did not set is a default that can change under you.
- **A component that quietly drops input is a silent fallback**, even when it
  is someone else's. Wrap it so it fails loud.
- **Check a study's recipe on your own corpus, models and hardware before
  building it.** The study's gains came from a large model writing contexts
  and a fast reranker; neither is what runs here.
- **A model's text does not belong inside the evidence** unless it is measured
  to be true, and here it was not.
