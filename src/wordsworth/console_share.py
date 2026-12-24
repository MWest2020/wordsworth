# SPDX-License-Identifier: MIT
"""The console's share pages (console-share): "Delen" on a document, a topic
or a dossier, through the same gate, issue function and audit as
`POST /grants` (`shares.share`, `shares.revoke` -- `console-share-service`).
This module adds no widening of its own; see design.md "Decisions".

Every route declares `guard` as a dependency, the same `gates.grant_admin`
the API's grant routes call, so it runs before FastAPI validates the form:
a non-issuer gets 403 for an empty POST as for a full one, never 422 (#645).
`grant_store_for` and `audit` are the session-scoped helpers `api.py` already
resolves for `POST /grants`; this reuses them rather than deciding "factory or
singleton" a second time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import dossiers, read_gate, share_reads, share_scope, shared_documents
from . import topics as topics_mod
from .models import BoxMap, Document, Topic
from .search_index import SearchUnavailable
from . import roles as roles_mod
from .shares import DOCUMENT, DOSSIER, TOPIC, Scope, ShareError, ShareNotFound
from .shares import revoke as revoke_share
from .shares import share as issue_share

DEFAULT_PPL = 0
DEFAULT_DAYS = 30


def _scope(session, document: str, topic: str, dossier: str) -> tuple[Scope, str]:
    """The scope these query/form values name, and what to call it -- never a
    filename (design.md, "No value in any message"). Raises `ShareError`,
    same as `shares.share`, so one handler covers both the preview and the
    issue."""
    if document:
        try:
            doc_id = UUID(document)
        except ValueError:
            raise ShareError("onbekend document")
        return Scope(DOCUMENT, doc_id), shared_documents.neutral_label(
            session.get(Document, doc_id))
    if topic:
        try:
            topic_id = UUID(topic)
        except ValueError:
            raise ShareError("onbekend onderwerp")
        found = session.get(Topic, topic_id)
        if found is None:
            raise ShareError("onbekend onderwerp")
        return (Scope(TOPIC, topic_id),
               f"onderwerp {topics_mod.display_name(found)}")
    if dossier:
        found = dossiers.named(session, dossier)
        if found is None:
            raise ShareError(f"dossier {dossier!r} bestaat niet")
        return Scope(DOSSIER, found.id), f"dossier {dossier}"
    raise ShareError("geen document, onderwerp of dossier gekozen")


def _active_roles(session) -> list[str]:
    return [r.name for r in roles_mod.listing(session)
            if r.active and r.name != roles_mod.ADMIN]


def _documents(session, ids: list[str]) -> list[dict]:
    out = []
    for doc_id in ids:
        uid = UUID(doc_id)
        out.append({
            "id": doc_id,
            "label": shared_documents.neutral_label(session.get(Document, uid)),
            "has_pdf": session.get(BoxMap, uid) is not None,
        })
    return out


def mount(router, session_factory, TEMPLATES, guard, caller, grant_store_for,
         audit, search_index, maintenance=None) -> None:
    issuer = [Depends(guard)]
    # Maintenance first, as before. `console.py` hands the `Gate` itself where
    # there is one, so GateFirst runs the issuer check before the body is read.
    gated = (dict(dependencies=[Depends(maintenance), *issuer],
                  route_class_override=read_gate.GateFirst)
             if maintenance is not None else dict(dependencies=issuer))

    def _form(request, document, topic, dossier, fout=""):
        """The form, with a preview of what it would share. A scope or index
        problem found HERE overrides `fout`: it is the current, re-checked
        reason, where `fout` (when given) is one `share_post` already found
        for a reason the preview cannot see for itself (a bad ppl or expiry)."""
        with session_factory() as session:
            label, count, status_code = None, 0, 200
            try:
                scope, label = _scope(session, document, topic, dossier)
                count = len(share_scope.resolve(session, scope, search_index))
            except (ShareError, share_scope.ScopeError) as exc:
                fout, status_code = str(exc), 200
            except SearchUnavailable:
                fout = "De zoekindex is niet bereikbaar; er is niets gedeeld."
                status_code = 503
            return TEMPLATES.TemplateResponse(request, "share.html", {
                "fout": fout, "document": document, "topic": topic,
                "dossier": dossier, "label": label, "count": count,
                "roles": _active_roles(session), "caller": caller(request)},
                status_code=status_code)

    @router.get("/share", response_class=HTMLResponse, include_in_schema=False,
                dependencies=issuer)
    def share_form(request: Request, document: str = "", topic: str = "",
                   dossier: str = ""):
        return _form(request, document, topic, dossier)

    def share_post(request: Request, recipient: str = Form(...),
                   document: str = Form(""), topic: str = Form(""),
                   dossier: str = Form(""), ppl: str = Form(""),
                   role: str = Form(""), expires_days: str = Form("")):
        try:
            days = int(expires_days) if expires_days.strip() else DEFAULT_DAYS
            if days < 1:
                raise ValueError
        except ValueError:
            return _form(request, document, topic, dossier,
                        "de geldigheid moet een geheel aantal dagen zijn, "
                        "ten minste 1")
        ppl_value = None
        if ppl.strip():
            try:
                ppl_value = int(ppl)
            except ValueError:
                return _form(request, document, topic, dossier,
                            "ppl must be 0..3")
        role_value = role.strip() or None
        if ppl_value is None and role_value is None:
            ppl_value = DEFAULT_PPL
        expires_at = datetime.now(timezone.utc) + timedelta(days=days)
        with session_factory() as session:
            try:
                scope, _ = _scope(session, document, topic, dossier)
                result = issue_share(
                    session, grant_store_for(session), audit(session), scope,
                    recipient, ppl=ppl_value, role=role_value,
                    expires_at=expires_at, actor=caller(request),
                    index=search_index)
            except ShareError as exc:
                return _form(request, document, topic, dossier, str(exc))
            except SearchUnavailable:
                return _form(request, document, topic, dossier)
            session.commit()
            share_id = result.share_id
        return RedirectResponse(f"/console/shares/{share_id}", status_code=303)

    router.add_api_route("/share", share_post, methods=["POST"],
                         include_in_schema=False, **gated)

    @router.get("/shares", response_class=HTMLResponse, include_in_schema=False,
                dependencies=issuer)
    def shares_list(request: Request):
        with session_factory() as session:
            rows, total = share_reads.listing(session)
        return TEMPLATES.TemplateResponse(request, "shares.html", {
            "rows": rows, "total": total, "caller": caller(request)})

    @router.get("/shares/{share_id}", response_class=HTMLResponse,
                include_in_schema=False, dependencies=issuer)
    def share_page(request: Request, share_id: str):
        with session_factory() as session:
            found = share_reads.get(session, share_id)
            if found is None:
                raise HTTPException(status_code=404, detail="unknown share")
            documents = _documents(session, found["document_ids"])
        return TEMPLATES.TemplateResponse(request, "share_result.html", {
            **found, "documents": documents, "caller": caller(request)})

    def revoke_post(request: Request, share_id: str):
        with session_factory() as session:
            try:
                revoke_share(session, grant_store_for(session), audit(session),
                            share_id, actor=caller(request))
            except ShareNotFound:
                raise HTTPException(status_code=404, detail="unknown share")
            session.commit()
        return RedirectResponse(f"/console/shares/{share_id}", status_code=303)

    router.add_api_route("/shares/{share_id}/revoke", revoke_post,
                         methods=["POST"], include_in_schema=False, **gated)
