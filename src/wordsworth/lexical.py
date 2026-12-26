# SPDX-License-Identifier: MIT
"""BM25 in process, over a small pool of texts (change contextual-passages-and-rerank).

The index ranks documents. Ranking the *passages* of the documents a search
already found happens here, in process, over that pool only: the passages and
their contexts are not separate entries in the index.

It follows the index's lexical query (`opensearch_index._bm25`) as closely as a
few lines allow: the same two fields, the same boost, the same BM25 constants
(Lucene's defaults, k1 1.2 and b 0.75):

- ``text``: lowercase, accents folded, Dutch stopwords out. The index also
  stems; this does not (no Dutch stemmer is a dependency), which the n-gram
  field below partly makes up for. Said here because the numbers differ.
- ``recall``: every 3-to-18-character substring of each token on the indexed
  side, whole terms on the query side, so "kosten" finds "kostenonderbouwing".

Score = 3 x BM25(text) + BM25(recall), as ``most_fields`` with ``text^3``.
The inverse document frequency is the pool's, so a score means something only
inside one pool. Deterministic: ties keep the pool's order.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

K1, B = 1.2, 0.75
MIN_GRAM, MAX_GRAM = 3, 18

#: The Snowball Dutch stop list, which OpenSearch's ``_dutch_`` set is.
DUTCH_STOP = frozenset("""
de en van ik te dat die in een hij het niet zijn is was op aan met als voor had
er maar om hem dan zou of wat mijn men dit zo door over ze zich bij ook tot je
mij uit der daar haar naar heb hoe heeft hebben deze u want nog zal me zij nu ge
geen omdat iets worden toch al waren veel meer doen toen moet ben zonder kan hun
dus alles onder ja eens hier wie werd altijd doch wordt wezen kunnen ons zelf
tegen na reeds wil kon niets uw iemand geweest andere""".split())


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(c))


def terms(text: str) -> list[str]:
    """Tokens as the ``text`` field sees them (and the query side of both)."""
    return [t for t in re.findall(r"\w+", _fold(text)) if t not in DUTCH_STOP]


def grams(tokens: list[str]) -> Counter:
    out: Counter = Counter()
    for tok in tokens:
        n = len(tok)
        for size in range(MIN_GRAM, min(MAX_GRAM, n) + 1):
            for start in range(0, n - size + 1):
                out[tok[start:start + size]] += 1
    return out


class Pool:
    """A fixed set of texts, ranked by BM25 against one query at a time."""

    def __init__(self, texts: list[str]):
        toks = [terms(t) for t in texts]
        self._fields = [[Counter(t) for t in toks], [grams(t) for t in toks]]
        self._lengths = [[len(t) for t in toks],
                         [sum(c.values()) for c in self._fields[1]]]
        self._avg = [(sum(ls) / len(ls)) if ls else 0.0 for ls in self._lengths]
        self.size = len(texts)

    def _field(self, f: int, query: list[str]) -> list[float]:
        counts, lengths, avg = self._fields[f], self._lengths[f], self._avg[f] or 1.0
        scores = [0.0] * self.size
        for term in dict.fromkeys(query):     # first-seen order: same sum every run
            df = sum(1 for c in counts if term in c)
            if not df:
                continue
            idf = math.log(1 + (self.size - df + 0.5) / (df + 0.5))
            for i, c in enumerate(counts):
                tf = c.get(term, 0)
                if tf:
                    norm = K1 * (1 - B + B * lengths[i] / avg)
                    scores[i] += idf * tf * (K1 + 1) / (tf + norm)
        return scores

    def scores(self, query: str) -> list[float]:
        q = terms(query)
        text, recall = self._field(0, q), self._field(1, q)
        return [3 * a + b for a, b in zip(text, recall)]

    def ranked(self, query: str, limit: int | None = None) -> list[int]:
        """Indices of the texts with a score above zero, best first."""
        s = self.scores(query)
        order = sorted((i for i in range(self.size) if s[i] > 0), key=lambda i: (-s[i], i))
        return order[:limit] if limit is not None else order
