# SPDX-License-Identifier: MIT
""""Gedeeld met mij" (``share-recipient-read``): the documents shared with
the caller, and only those -- every logged-in caller gets this page, reader
or not, because it is the one place a recipient who holds no other right can
land.

Built from ``shared_documents.listing``, the same query the ``document-read``
gate decides with, so this page can never list a document the door would
refuse -- or the other way round.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from . import shared_documents


def mount(router, session_factory, TEMPLATES, guard, caller) -> None:
    @router.get("/gedeeld", response_class=HTMLResponse, include_in_schema=False)
    def gedeeld(request: Request):
        who = caller(request)
        reader = True
        if guard is not None:
            try:
                guard(request)
            except HTTPException:
                reader = False
        with session_factory() as session:
            rows = shared_documents.listing(session, who, shared_documents._now())
        return TEMPLATES.TemplateResponse(request, "gedeeld.html", {
            "rows": rows, "caller": who, "shared_only": not reader})
