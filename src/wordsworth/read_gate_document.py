# SPDX-License-Identifier: MIT
"""The ``document-read`` gate (``share-recipient-read``): a declared FastAPI
dependency, like the caller-right gates in ``read_gate``, admitting a corpus
reader as before or the recipient of a live, document-scoped grant on the
one document the route names.

Lives in its own module, like ``read_gate_maintenance.py``, to keep
``read_gate.py`` under AGENTS.md's 200-line cap.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, Request

from . import shared_documents
from .auth import authorize_corpus_read, authorize_document_read
from .read_gate import Gate


class DocumentReadGate(Gate):
    """Refuses with the corpus-read gate's own detail, word for word, unless
    the caller is on the corpus-read list or is the recipient of a live
    share on this document. Sets ``request.state.shared_only`` to whether the
    admission rested on the share alone, so the route and the console page
    can narrow what they show.

    A reader on the list is admitted without the database ever being
    touched: ``authorize_corpus_read`` is checked first, and only a caller it
    refuses causes a session to open."""

    def __init__(self, labels: list[str], session_factory) -> None:
        super().__init__("document-read",
                         "caller not authorized for corpus read",
                         lambda caller: authorize_corpus_read(caller, labels))
        self._labels = labels
        self._session_factory = session_factory

    def __call__(self, request: Request) -> None:
        caller = getattr(request.state, "caller", None)
        if authorize_corpus_read(caller, self._labels):
            request.state.shared_only = False
            return
        shared = False
        document_id = _document_id(request)
        if document_id is not None and self._session_factory is not None:
            with self._session_factory() as session:
                shared = shared_documents.is_shared(
                    session, caller, document_id, shared_documents._now())
        if not authorize_document_read(caller, self._labels, shared=shared):
            raise HTTPException(status_code=403, detail=self._detail)
        request.state.shared_only = True


def _document_id(request: Request) -> UUID | None:
    raw = request.path_params.get("document_id")
    if raw is None:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None
