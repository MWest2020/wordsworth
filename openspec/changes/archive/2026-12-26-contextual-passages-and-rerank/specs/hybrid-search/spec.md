## MODIFIED Requirements

### Requirement: The final ranking does not shut out long documents

The final ranking over the recall set SHALL keep the fused RRF rank of the BM25
and kNN recall lists. It SHALL NOT re-sort them by cosine against one embedding
per whole document: on the Woo measurement collection of change
`long-documents-rank-fairly` that re-sort found not one of the longest third of
documents by its own title (Recall@8 0.000). With the fused rank, Recall@8 SHALL
be above zero in every length third, and every change to ranking SHALL record
the values per third on that collection. No generative model and no clustering
SHALL influence the ranking.

A local cross-encoder MAY decide the order of the passages that become `/ask`
sources, behind `WORDSWORTH_RERANK` (default off). A cross-encoder scores; it
does not generate, and for the same model and input it gives the same scores.
A reranker that cannot answer SHALL be an error, never the fused order passed
on as reranked. The switch SHALL stay off in production: measured on two CPU
threads of the agent host, 10 candidates of 40 words cost 14 s median a
question for no recall gain, and 30 candidates did worse at 69 s (change
`contextual-passages-and-rerank`, decided by Mark 2026-12-26, wordsworth
#652); switching it on needs a new measurement on the hardware it would run
on and Mark's decision.

Known limitation, measured 2026-10-05 on the full index and accepted by Mark the
same day: the longest third is still found less often than the shortest
(Recall@8 0.400 against 0.731). Ranking by best passage closed the gap but
flipped the bias, filling the top 8 with long documents and missing the
windpark question; that variant is not the default.

#### Scenario: Relevant document ranks first

- **WHEN** a hybrid search is run for a query strongly matching one document
- **THEN** that document is ranked first

#### Scenario: A long document that answers is among the sources

- **WHEN** `/ask` is asked "Welke afspraken zijn gemaakt over het windpark en
  de natuurcompensatie"
- **THEN** a document containing "windpark" is among the top 8 hybrid hits

#### Scenario: No length third is shut out

- **WHEN** the ranking is measured on the Woo collection
- **THEN** Recall@8 is above zero for the short, middle and long third alike

#### Scenario: Rerank without passage sources is refused

- **WHEN** `WORDSWORTH_RERANK` is on and `WORDSWORTH_ASK_SOURCES` is `documents`
- **THEN** `/ask` fails with a configuration error instead of ignoring the switch

#### Scenario: A failing reranker raises

- **WHEN** `WORDSWORTH_RERANK` is on and the reranker is unreachable
- **THEN** `/ask` fails with `RerankError` and no answer is generated over the
  un-reranked passages
