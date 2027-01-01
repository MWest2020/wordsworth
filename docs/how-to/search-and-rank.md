---
status: current
last_reviewed: 2027-01-01
---

# Search and rank documents

Find documents by words or by meaning, ask a question over a dossier, group a
dossier into topics, and export a ranking. Everything you search is the
anonymised text: codes, never values. Every route is in the
[API reference](../reference/api.md#search-and-rank).

All of this works in the [local demo](local-demo.md), but the demo's
embeddings are a hash of the words and its language model only echoes, so the
order of results there says nothing about the real ranking.

## Before you start

An API key on the read list in `$K`, and the name of a dossier (or `alle` for
every dossier). A search without a scope is refused: leaving the scope out
must never silently mean "everything".

## Search by words

```sh
curl -s -H "X-API-Key: $K" "$API/search?q=parkeervergunning&dossier=Mijn%20dossier&size=10"
wordsworth search "parkeervergunning" --dossier "Mijn dossier"
```

BM25 with a Dutch analyser (stemming, stop words) and substring matching for
compound words, so `vergunning` also finds `parkeervergunning`.

## Search by meaning

```sh
curl -s -H "X-API-Key: $K" "$API/hybrid?q=wie%20mag%20er%20parkeren&dossier=Mijn%20dossier"
wordsworth hybrid "wie mag er parkeren" --dossier "Mijn dossier"
```

Words and meaning together: BM25 and a vector search over `bge-m3`
embeddings, fused by rank. Read the hits **in the order they come**; the
`score` field is not what they are sorted by.

In the console, a search result also shows the passage that matched the
question best ([why a result matched](../explanation/why-a-result-matched.md)).

## Narrow to a topic

Compute the topics of a dossier once, then search within one:

```sh
curl -s -X POST -H "X-API-Key: $K" "$API/dossiers/<dossier_id>/topics"
curl -s -H "X-API-Key: $K" "$API/search?q=subsidie&dossier=Mijn%20dossier&topic=<topic_id>"
```

Topics are named from their distinguishing terms. Give one a human name with
`PATCH /topics/<id>` `{"name": "…"}`, or let the local model propose one with
`POST /topics/<id>/label` ([topics](topics.md)). A topic narrows the results;
it never changes their order.

## Ask a question

```sh
curl -s -H "X-API-Key: $K" "$API/ask?q=Wat%20kost%20de%20vergunning%3F&dossier=Mijn%20dossier&k=5"
wordsworth ask "Wat kost de vergunning?" --dossier "Mijn dossier"
```

A local language model answers from what search found (whole documents, or
their best passages where the installation sets `WORDSWORTH_ASK_SOURCES=passages`)
and cites the documents it used. `budget` in the response says whether every source fitted in the
model's window. The answer is only as good as the passages found; check the
cited documents ([`/ask` over passages](ask-passages-and-rerank.md)).

## Export a ranking

```sh
curl -s -H "X-API-Key: $K" -o ranking.csv "$API/export/ranking.csv?query=parkeervergunning&k=50"
```

A CSV (rank, document id, score, object key) that opens in a spreadsheet. It is
the BM25 ranking over every dossier: this export has no dossier scope yet.

## What you cannot find

- **A real value.** Searching for a person's name finds nothing, because the
  index holds only the code. Searching by value through the key service, for
  someone with a grant, is proposed in `openspec/changes/search-by-value`.
- **A code.** Codes are not meant as search terms; ask a person with a grant
  instead.
- **An ordinary word the detector took for personal data.** It was replaced in
  the index too. If that happens, report it (`POST /documents/{id}/feedback`)
  so the detection lists can be corrected
  ([anonymise a document](anonymise-a-document.md#5-report-a-mistake)).

How well ranking does on real documents, and where it is weak (long
documents), is in [limits and evaluation](../explanation/limits-and-evaluation.md#search-and-ranking).
