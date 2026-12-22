"""The search seam (driver/protocol pattern) and an in-memory test double.

The pipeline depends on the `SearchIndex` protocol, never on OpenSearch directly.
`hybrid_search` returns an RRF-fused recall set (with vectors); the final ranking
(zeef cosine) is applied by the hybrid orchestration, not here."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from zeef.similarity import cosine

from .rrf import fuse_ranked_ids


class SearchUnavailable(RuntimeError):
    """The index could not be reached — a transport failure, not a bad query.

    Part of the seam on purpose: a caller should be able to tell "search is
    down" from "your query was rejected" without knowing which driver is
    underneath. Those two need different words on screen. One is nothing the
    reader can act on and leaves the rest of the console working; the other is
    theirs to fix.

    Before this existed both arrived as a bare exception and the console showed
    the class name, so an outage read as a mistake by whoever was searching.
    """


@dataclass
class Hit:
    document_id: str
    score: float
    object_key: str | None = None
    vector: list[float] | None = None
    text: str | None = None  # de-identified index text (RAG sources)


@dataclass
class IndexedDocument:
    """Wat er van een geïndexeerd document nodig is om onderwerpen te berekenen:
    de tekst waarop gerekend wordt, de vector, en waar het nu in zit."""

    document_id: str
    text: str
    vector: list[float] | None
    topics: list[str]
    #: De externe identiteit (`object_key`). Nodig zodra een meting de berekende
    #: indeling naast een bekende moet leggen: die bekende indeling kent de
    #: interne uuid niet.
    object_key: str | None = None


@runtime_checkable
class SearchIndex(Protocol):
    def ensure_ready(self) -> None: ...
    #: Writes the whole document. ``passages`` are the vectors of its passages
    #: (`wordsworth.passages`); like ``vector``, leaving them out drops them, so
    #: every indexing path computes them from the text it writes. Same for
    #: ``topics``: a caller that wants to keep a document's onderwerp-
    #: lidmaatschap through a re-index reads it first (`topics_of`) and passes
    #: it back — `reanonymize` does this; `process`'s first index has nothing
    #: to keep.
    def index(self, document_id: str, text: str, object_key: str,
              vector: list[float] | None = None,
              dossiers: list[str] | None = None,
              passages: list[list[float]] | None = None,
              topics: list[str] | None = None) -> None: ...
    # ``only`` is the scope: a list of dossier ids, or None for every dossier.
    # None means "all" ONLY here, where it arrives from a caller that said so —
    # the API refuses a missing scope before it ever gets this far.
    # ``topic`` narrows further, to one topic within the dossier. Like the
    # dossier scope it is a filter and never a must: a topic says what a group
    # of documents is about, not which of them answers the question. Letting it
    # move the score would make "resembles its neighbours" a form of relevance.
    def search(self, query: str, size: int = 10,
               only: list[str] | None = None,
               topic: str | None = None) -> list[Hit]: ...
    #: ``knn`` -- "document": the kNN half compares with each document's one
    #: embedding; "passage": with its passages, a document ranked by its best
    #: (change long-documents-rank-fairly, candidate 2a).
    def hybrid_search(self, query: str, query_vector: list[float],
                      recall: int = 50,
                      only: list[str] | None = None,
                      topic: str | None = None,
                      knn: str = "document",
                      fetch: int | None = None) -> list[Hit]: ...
    #: ``fetch``: return at most this many hits, the first in fused order
    #: (None: all ``recall``). The order never depends on it.
    #: Set ONLY the passages of an indexed document -- the backfill's partial
    #: update, for the same reason as `set_dossiers`. Returns whether it was
    #: there.
    def set_passages(self, document_id: str, passages: list[list[float]]) -> bool: ...
    #: The passage vectors of these documents, for the console to show the
    #: passage closest to the question (search-matching-passage). At most ten
    #: ids (`passage_reads.MAX_IDS`), else ``ValueError``; a transport failure
    #: is `SearchUnavailable`; an id without passages is absent or has [].
    def passages_of(self, ids: list[str]) -> dict[str, list[list[float]]]: ...
    #: (document id, text) of indexed documents that have no passages yet, for
    #: the backfill to find what is left.
    def missing_passages(self, limit: int = 100) -> list[tuple[str, str]]: ...
    # Change ONLY the dossiers of a document. Re-indexing to move a membership
    # replaces the whole document, and a caller who forgets `vector=` silently
    # destroys the embedding — with no error, no audit record, and no way to
    # notice except results that are not there. That happened to 770 documents
    # on 2026-09-18. A membership change has no business touching the text or
    # the vector, so it does not get the chance.
    #: Returns whether the document was there. A membership change updates what
    #: exists; it does not index a document that never got through the straat —
    #: that is a different problem and hiding it here would bury it.
    def set_dossiers(self, document_id: str, dossiers: list[str]) -> bool: ...
    #: Same partial update, for topic membership. Returns whether the document
    #: was there.
    def set_topics(self, document_id: str, topics: list[str]) -> bool: ...
    #: The topics this document currently carries, or [] if none (or not
    #: indexed). The read half of keeping a membership through `index()`'s
    #: full replace: a caller reads this before re-indexing and passes the
    #: result back as `index(..., topics=...)`.
    def topics_of(self, document_id: str) -> list[str]: ...
    #: Everything in one dossier, for computing topics over it. Over the index
    #: and not the database: a topic narrows searching, and the index is what is
    #: searchable.
    def documents_in(self, dossier: str,
                     limit: int = 10000) -> list[IndexedDocument]: ...
    #: Remove one document's entry. Returns whether it was there; a document
    #: that never got indexed is not an error to delete. For a superseded copy
    #: (one-document-per-object): search must not return the same object twice.
    def delete(self, document_id: str) -> bool: ...
    #: Is this document currently indexed? A read, never a mutation -- the
    #: dry-run half of a deletion needs to report what `delete` WOULD remove
    #: without removing it.
    def exists(self, document_id: str) -> bool: ...
    def has_object_key(self, object_key: str) -> bool:
        """Is a document with this content key already in the index? Used for
        idempotent ingest — the index is the source of truth for 'searchable',
        so recreating it correctly makes those documents eligible again."""
        ...


def _terms(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


@dataclass
class InMemoryIndex:
    """Term-overlap BM25 stand-in + cosine kNN — enough to prove wiring in tests."""

    _docs: dict[str, tuple[str, str, list[float] | None]] = field(default_factory=dict)
    #: document id -> the dossiers it belongs to. A document in two dossiers is
    #: ONE entry with two values, not two entries.
    _dossiers: dict[str, set[str]] = field(default_factory=dict)
    #: document id -> the topics it belongs to.
    _topics: dict[str, set[str]] = field(default_factory=dict)
    #: document id -> its passage vectors.
    _passages: dict[str, list[list[float]]] = field(default_factory=dict)

    def ensure_ready(self) -> None:
        pass

    def index(self, document_id, text, object_key, vector=None,
              dossiers=None, passages=None, topics=None) -> None:
        self._docs[document_id] = (text, object_key, vector)  # idempotent upsert
        self._dossiers[document_id] = set(dossiers or ())
        self._topics[document_id] = set(topics or ())  # vervangt; caller geeft bestaande terug
        if passages:
            self._passages[document_id] = list(passages)
        else:
            self._passages.pop(document_id, None)   # replaced, like the vector

    def set_passages(self, document_id, passages) -> bool:
        if document_id not in self._docs:
            return False
        self._passages[document_id] = list(passages)
        return True

    def passages_of(self, ids) -> dict[str, list[list[float]]]:
        from .passage_reads import read

        return read(lambda ids: {d: list(self._passages[d]) for d in ids
                                 if d in self._passages}, ids, "memory")

    def missing_passages(self, limit: int = 100) -> list[tuple[str, str]]:
        return [(d, t) for d, (t, _k, _v) in self._docs.items()
                if d not in self._passages][:limit]

    # Change ONLY the dossiers of a document. Re-indexing to move a membership
    # replaces the whole document, and a caller who forgets `vector=` silently
    # destroys the embedding — with no error, no audit record, and no way to
    # notice except results that are not there. That happened to 770 documents
    # on 2026-09-18. A membership change has no business touching the text or
    # the vector, so it does not get the chance.
    def set_dossiers(self, document_id, dossiers) -> bool:
        if document_id not in self._docs:
            return False
        self._dossiers[document_id] = set(dossiers or ())
        return True

    def set_topics(self, document_id, topics) -> bool:
        if document_id not in self._docs:
            return False
        self._topics[document_id] = set(topics or ())
        return True

    def topics_of(self, document_id) -> list[str]:
        return sorted(self._topics.get(document_id, set()))

    def delete(self, document_id) -> bool:
        self._dossiers.pop(document_id, None)
        self._topics.pop(document_id, None)
        self._passages.pop(document_id, None)
        return self._docs.pop(document_id, None) is not None

    def exists(self, document_id) -> bool:
        return document_id in self._docs

    def documents_in(self, dossier: str, limit: int = 10000
                     ) -> list[IndexedDocument]:
        return [
            IndexedDocument(doc_id, text, vector,
                            sorted(self._topics.get(doc_id, set())), key)
            for doc_id, (text, key, vector) in self._docs.items()
            if dossier in self._dossiers.get(doc_id, set())
        ][:limit]

    def has_object_key(self, object_key: str) -> bool:
        return any(key == object_key for _t, key, _v in self._docs.values())

    def _in_scope(self, doc_id, only, topic=None) -> bool:
        if only is not None and not self._dossiers.get(doc_id, set()) & set(only):
            return False
        return topic is None or topic in self._topics.get(doc_id, set())

    def _lexical(self, query: str, only=None, topic=None) -> list[tuple[str, float]]:
        q = set(_terms(query))
        scored = []
        for doc_id, (text, _key, _vec) in self._docs.items():
            if not self._in_scope(doc_id, only, topic):
                continue
            score = float(sum(1 for t in _terms(text) if t in q))
            if score > 0:
                scored.append((doc_id, score))
        scored.sort(key=lambda p: p[1], reverse=True)
        return scored

    def search(self, query: str, size: int = 10, only=None, topic=None) -> list[Hit]:
        return [
            Hit(doc_id, score, self._docs[doc_id][1])
            for doc_id, score in self._lexical(query, only, topic)[:size]
        ]

    def hybrid_search(self, query, query_vector, recall: int = 50,
                      only=None, topic=None, knn: str = "document",
                      fetch: int | None = None) -> list[Hit]:
        lexical_ids = [doc_id for doc_id, _ in self._lexical(query, only, topic)]
        if knn == "passage":
            pairs = ((d, max(cosine(query_vector, v) for v in vs))
                     for d, vs in self._passages.items()
                     if vs and self._in_scope(d, only, topic))
        else:
            pairs = ((doc_id, cosine(query_vector, vec))
                     for doc_id, (_t, _k, vec) in self._docs.items()
                     if vec and self._in_scope(doc_id, only, topic))
        knn = sorted(pairs, key=lambda p: p[1], reverse=True)
        knn_ids = [doc_id for doc_id, _ in knn]
        fused = fuse_ranked_ids([lexical_ids, knn_ids])[:recall]
        if fetch is not None:
            fused = fused[:max(0, fetch)]
        return [
            Hit(d, 0.0, self._docs[d][1], self._docs[d][2], self._docs[d][0])
            for d in fused
        ]
