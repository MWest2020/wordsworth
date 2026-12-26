## ADDED Requirements

### Requirement: Passage-level recall is reported

An evaluation of passage sources SHALL report, per length third, besides
Recall@8 over documents: the share of queries for which a passage of the
relevant document is among the passages handed to the model, the share for
which the first retrieval stage held the relevant document, the size of the
sources in words, how many documents the passages came from, and the median
and p95 time of the retrieval and rerank stages. Stage 1 SHALL be the
production configuration (document kNN, the production width).

#### Scenario: Passage-level figures per third

- **WHEN** `woo_context_eval.py score` is run on the Woo collection
- **THEN** every passage configuration reports `recall@8`, `passage@8`,
  `stage1`, `words` and `docs` for the short, middle and long third, and BM25
  alone is measured in the same run as the reference
