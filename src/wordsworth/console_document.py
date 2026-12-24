# SPDX-License-Identifier: MIT
"""The document page (``share-recipient-read``), moved out of ``console.py``
so it can declare the ``document-read`` guard instead of the plain
corpus-read one: a caller admitted by a share alone reaches this page too.

What such a caller sees is narrower. ``console_data.grants_for`` lists every
active grant on the document "whoever they belong to" (the demonstration, for
a reader) and would show a recipient the names of everyone else the document
was shared with; ``reveal_history`` and the declared combinations are the
same kind of information about other people's use of the document, not about
this one share. So a caller admitted by a share alone gets his own grants
only (from ``shared_documents.live_shares``, not ``grants_for`` filtered
afterwards -- that function caps at 50 rows before anything is filtered, and
a recipient's own grant could fall outside the cap), no reveal history, no
declared combinations, and no filename: ``shared_documents.neutral_label``
instead of ``console_data.label``, because a filename is not pseudonymised
and Woo filenames often hold names.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import Request
from fastapi.responses import HTMLResponse

from . import console_data, console_pdf, shared_documents
from .models import Document, DocumentText
from .pipeline import current_state


def mount(router, session_factory, TEMPLATES, document_guard, caller,
         pdf_views, declared, may_issue=None) -> None:
    @router.get("/documents/{document_id}", response_class=HTMLResponse,
                include_in_schema=False)
    def document(request: Request, document_id: UUID):
        if document_guard is not None:
            document_guard(request)
        shared_only = bool(getattr(request.state, "shared_only", False))
        with session_factory() as session:
            row = session.get(DocumentText, document_id)
            doc = session.get(Document, document_id)
            state = current_state(session, document_id) if doc else None
            counts = console_data.types_per_document(session).get(document_id, {})
            unbroken: list[dict] = []
            carried: list[dict] = []
            if shared_only:
                key = shared_documents.neutral_label(doc)
                who = caller(request)
                shares = shared_documents.live_shares(
                    session, who, shared_documents._now(), document_id)
                grants = [
                    {"grant_id": g.grant_id, "recipient": g.recipient,
                     "types": sorted(g.allowed_types or []), "status": g.status,
                     "expires_at": g.expires_at, "scope": "dit document"}
                    for g in shares]
                revoked, history = 0, []
            else:
                key = console_data.label(doc)
                declared_rows = declared(session)
                present = {t.upper() for t in counts}
                unbroken = [d for d in declared_rows
                            if not ({t.upper() for t in d["types"]} & present)]
                carried = [d for d in declared_rows
                          if {t.upper() for t in d["types"]} <= present]
                grants, revoked = console_data.grants_for(session, document_id)
                history = console_data.reveal_history(session, document_id)
            pdf = console_pdf.state(session, document_id, console_pdf.current_lists_hash(),
                                    pdf_views=pdf_views)
        from .pii_categories import known_types

        return TEMPLATES.TemplateResponse(request, "document.html", {
            "id": str(document_id), "key": key,
            # De keuzelijst komt uit het typeregister, niet uit een lijstje
            # hier: anders kan iemand straks iets melden dat het systeem niet
            # kent, of andersom.
            "types": known_types(),
            "state": state.value if state else "—",
            "parts": console_data.marked(row.anonymized_text if row else ""),
            "missing": row is None, "counts": sorted(counts.items()),
            "unbroken": unbroken, "carried": carried,
            "grants": grants, "revoked": revoked, "history": history,
            "caller": caller(request), "pdf": pdf, "shared_only": shared_only,
            "may_issue": bool(may_issue and not shared_only
                             and may_issue(request))})
