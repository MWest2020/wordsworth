# SPDX-License-Identifier: MIT
"""Sharing from the console (console-share): a "Delen" action on a document,
a topic or a dossier that issues grants through the same gate, the same
function and the same audit as ``POST /grants``.

All five routes are body-guarded (``mag_beheren``), like the other console
write surfaces (``console_roles.py``): the gate is not declared on the route
because these take a form body or an id path, not a plain lookup, so
``GateFirst`` buys nothing over calling it first in the body. The two POSTs
additionally declare the maintenance gate, the way ``console_roles.py`` does.

The expiry is a plain ISO-8601 string, like ``POST /grants`` takes -- not a
native ``datetime-local`` input, which cannot carry a UTC offset and would
make every submission "naive" (and therefore refused) by construction.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import console_data, read_gate
from . import dossiers as dossiers_mod
from . import roles as roles_mod
from . import shared_documents
from . import shares as shares_mod
from . import topics as topics_mod
from .audit import current_state
from .models import BoxMap, Document, Topic
from .search_index import SearchUnavailable

#: The least by default: a share's form pre-fills these.
DEFAULT_PPL = 0
DEFAULT_DAYS = 30


def _scope(document: str, topic: str, dossier: str) -> tuple[str, str] | None:
    if document:
        return ("document", document)
    if topic:
        return ("topic", topic)
    if dossier:
        return ("dossier", dossier)
    return None


def _describe(session, scope: tuple[str, str] | None) -> tuple[str, int | None]:
    """(label, live count) for the form -- never touches the search index: a
    topic's count here is the last computed one, not a live read."""
    if scope is None:
        return "", None
    kind, raw = scope
    try:
        if kind == "document":
            doc = session.get(Document, UUID(raw))
            if doc is None:
                return "", None
            live = not console_data.is_hidden(
                current_state(session, doc.id), doc.superseded_by)
            return shared_documents.neutral_label(doc), 1 if live else 0
        if kind == "dossier":
            dossier = dossiers_mod.named(session, raw)
            if dossier is None:
                return raw, None
            return dossier.name, len(shares_mod.live_document_ids(session, dossier.id))
        if kind == "topic":
            topic = session.get(Topic, UUID(raw))
            if topic is None:
                return "", None
            return topics_mod.display_name(topic), topic.document_count
    except ValueError:
        return "", None
    return "", None


def _default_expiry() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=DEFAULT_DAYS)).isoformat()


def mount(router, session_factory, TEMPLATES, mag_beheren, caller, audit,
         grant_store, search_index, maintenance=None) -> None:
    """``mag_beheren`` is console.py's own grant-admin wrapper (``_mag_beheren``
    around ``gates.grant_admin``) -- the same gate ``POST /grants`` calls."""
    gated = (dict(dependencies=[Depends(maintenance)],
                  route_class_override=read_gate.GateFirst)
             if maintenance is not None else {})

    def _form(request, scope, fout="", recipient="", role="", ppl="",
             expires_at="", status_code=200):
        with session_factory() as session:
            label, live = _describe(session, scope)
            actieve_rollen = [r.name for r in roles_mod.listing(session)
                              if r.active and r.name != roles_mod.ADMIN]
        return TEMPLATES.TemplateResponse(request, "share.html", {
            "scope": scope, "label": label, "live": live, "fout": fout,
            "recipient": recipient, "role": role, "ppl": ppl,
            "expires_at": expires_at or _default_expiry(),
            "default_ppl": DEFAULT_PPL, "roles": actieve_rollen,
            "caller": caller(request)}, status_code=status_code)

    @router.get("/share", response_class=HTMLResponse, include_in_schema=False)
    def share_form(request: Request, document: str = "", topic: str = "",
                   dossier: str = ""):
        if mag_beheren is not None:
            mag_beheren(request)
        return _form(request, _scope(document, topic, dossier))

    def share_issue(request: Request, document: str = Form(""),
                    topic: str = Form(""), dossier: str = Form(""),
                    recipient: str = Form(""), ppl: str = Form(""),
                    role: str = Form(""), expires_at: str = Form("")):
        if mag_beheren is not None:
            mag_beheren(request)
        scope = _scope(document, topic, dossier)
        if scope is None:
            return _form(request, scope, "geen scope opgegeven", recipient,
                        role, ppl, expires_at)
        try:
            expires = (datetime.fromisoformat(expires_at) if expires_at.strip()
                      else datetime.fromisoformat(_default_expiry()))
            role_value = role.strip() or None
            ppl_value = int(ppl) if ppl.strip() else None
        except ValueError:
            return _form(request, scope, "ongeldige verloopdatum of PPL-waarde",
                        recipient, role, ppl, expires_at)
        if role_value is None and ppl_value is None:
            ppl_value = DEFAULT_PPL
        with session_factory() as session:
            try:
                result = shares_mod.share(
                    session, grant_store(session), audit(session), scope, recipient,
                    ppl=ppl_value, role=role_value, expires_at=expires,
                    actor=caller(request), index=search_index)
            except ValueError as exc:  # ShareError, or a malformed scope id
                return _form(request, scope, str(exc), recipient, role, ppl,
                            expires_at)
            except SearchUnavailable:
                return _form(
                    request, scope,
                    "De zoekindex is niet bereikbaar; er is niets gedeeld.",
                    recipient, role, ppl, expires_at, status_code=503)
            session.commit()
        return RedirectResponse(f"/console/shares/{result.share_id}",
                                status_code=303)

    router.add_api_route("/share", share_issue, methods=["POST"],
                         include_in_schema=False, **gated)

    @router.get("/shares", response_class=HTMLResponse, include_in_schema=False)
    def shares_list(request: Request):
        if mag_beheren is not None:
            mag_beheren(request)
        with session_factory() as session:
            rows, total = shares_mod.listing(session)
        return TEMPLATES.TemplateResponse(request, "shares.html", {
            "rows": rows, "total": total, "caller": caller(request)})

    def _result(request, share_id, fout=""):
        with session_factory() as session:
            found = shares_mod.get(session, share_id)
            docs = []
            for document_id in (found.document_ids if found else []):
                doc = session.get(Document, document_id)
                docs.append({
                    "id": str(document_id),
                    "label": shared_documents.neutral_label(doc),
                    "redacted": session.get(BoxMap, document_id) is not None})
        return TEMPLATES.TemplateResponse(request, "share_result.html", {
            "share": found, "docs": docs, "fout": fout,
            "caller": caller(request)}, status_code=404 if found is None else 200)

    @router.get("/shares/{share_id}", response_class=HTMLResponse,
                include_in_schema=False)
    def share_detail(request: Request, share_id: str):
        if mag_beheren is not None:
            mag_beheren(request)
        return _result(request, share_id)

    def share_revoke(request: Request, share_id: str):
        if mag_beheren is not None:
            mag_beheren(request)
        with session_factory() as session:
            try:
                shares_mod.revoke(session, grant_store(session), audit(session),
                                  share_id, actor=caller(request))
            except shares_mod.ShareError:
                return _result(request, share_id, "onbekende share")
            session.commit()
        return RedirectResponse(f"/console/shares/{share_id}", status_code=303)

    router.add_api_route("/shares/{share_id}/revoke", share_revoke,
                         methods=["POST"], include_in_schema=False, **gated)
