# SPDX-License-Identifier: MIT
"""A screen for reading what the pipeline produced (document-console).

The straat is followable today through an endpoint, an audit record and a
Prometheus counter. That serves whoever knows the API and is useless for the
conversation this project is about: put a document in front of someone, put the
pseudonymised version next to it, and ask whether it is right.

Two rules hold this module together.

It shows the ARTEFACT. The stored pseudonymised text, with its tokens marked —
not a re-run of the detectors over the source. A re-run answers "what would the
detectors say today", which is a different question from "what did the pipeline
do", and confusing the two is how you end up reporting on your instrument.

It has no way out of its own. Revealing happens through the existing grant-gated,
audited endpoint, called from the page with the viewer's own cookie — no
authorisation logic here, no keys here, no audit of its own. The rule that
matters is not "the console must not reveal" but "the console must not have a
second door"; a person using the same audited door with a screen instead of
``curl`` walks through the first one.

A refusal is therefore shown, not hidden. A department that does not hold the key
does not get it from a prettier page either, and watching that happen is the
demonstration.
"""
from __future__ import annotations

import re
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from . import combinations as _combinations
from . import console_data
from . import console_dossier
from . import console_list
from . import console_pdf
from . import console_search
from . import console_feedback
from . import console_roles
from . import console_topics
from .auth import CONSOLE_COOKIE
from .console_data import label, marked, reach, types_per_document
from .models import DeclaredCombination, Document, DocumentText
from .pipeline import current_state

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
#: Self-hosted fonts and stylesheet. A sovereignty demo that fetches its letters
#: from Google refutes itself in the network inspector, and this screen exists to
#: be looked at closely. Mounted on the app (see api.py) because a Mount added to
#: an APIRouter does not pick up the router's prefix.
STATIC_DIR = Path(__file__).parent / "static"


def build_router(session_factory, keys: dict[str, str],
                 search_index=None, guard=None, admin_guard=None,
                 audit=None, embedder=None, identity=None,
                 generator=None, pdf_views=True, maintenance=None) -> APIRouter:
    router = APIRouter(prefix="/console", tags=["console"])

    def _caller(request: Request) -> str:
        return request.scope.get("state", {}).get("caller", "onbekend")

    def _mag_lezen(request: Request) -> None:
        """Dezelfde poort als /documents/{id}/anonymized en /export.

        Zonder dit toont de console dezelfde gepseudonimiseerde tekst aan een
        beller die op die endpoints een 403 krijgt — en dan is de console de
        tweede deur die de docstring hierboven verbiedt.
        """
        if guard is not None:
            guard(request)

    def _mag_beheren(request: Request) -> None:
        """Dezelfde poort als POST /roles en POST /grants.

        Rollen bepalen wat iedereen met die rol mag zien; dat is geen kleiner
        recht dan een grant uitgeven, en dus geen lichtere poort. Stond deze
        pagina achter de léés-poort, dan was de console opnieuw de tweede deur
        die hij niet mag zijn — nu met een scherm waarmee je je eigen rechten
        kunt verruimen.
        """
        if admin_guard is not None:
            admin_guard(request)

    @router.get("/login", response_class=HTMLResponse, include_in_schema=False)
    def login_form(request: Request, fout: str = "", key: str = ""):
        """The key form — unless the identity provider already knows you.

        This page is exempt from authentication, so the middleware's caller is
        never set here. That used to mean it always showed the form, even to
        someone an identity provider already verified: the provider returns the
        browser HERE after login, and that person then sees a key form for no
        reason. The same `identity.caller(request)` the middleware would use is
        available on the request, so this page can ask it directly.

        `?key=1` always shows the form regardless. Behind an identity provider
        the assertion rides along on every request, so without this door a
        person there could never choose anything else. Logging in here sets the
        cookie, and a presented credential wins; /console/logout hands the
        identity back.
        """
        if key != "1" and identity is not None and identity.caller(request):
            return RedirectResponse("/console", status_code=303)
        return TEMPLATES.TemplateResponse(request, "login.html", {"fout": fout})

    @router.post("/login", include_in_schema=False)
    def login(request: Request, key: str = Form(...)):
        # Checked here, against the same key set the middleware uses, so that a
        # typo says so. Storing an unchecked key hands back a cookie that leads
        # to the same refusal — with the added confusion of having apparently
        # logged in. This decides whether to set a cookie; the middleware still
        # decides who gets in.
        if key not in keys:
            return TEMPLATES.TemplateResponse(
                request, "login.html",
                {"fout": "Die sleutel staat niet in de configuratie."},
                status_code=401)
        # The cookie holds the key itself, so it is exactly as strong as the
        # header: same key set, same label. HttpOnly keeps it away from script,
        # SameSite=strict keeps it off cross-site requests.
        r = RedirectResponse("/console", status_code=303)
        # Secure: de waarde ÍS de api-sleutel en Path=/ maakt hem geldig voor
        # elk endpoint. Zonder dit vlaggetje gaat hij mee over een http-verzoek
        # naar dezelfde host. Mijn docstring noemde HttpOnly en SameSite en sloeg
        # dit over.
        r.set_cookie(CONSOLE_COOKIE, key, httponly=True, samesite="strict",
                     secure=True, max_age=8 * 3600)
        return r

    @router.get("/logout", include_in_schema=False)
    def logout():
        """Without this, a stale cookie is a trap you escape only by digging
        through browser settings."""
        r = RedirectResponse("/console/login", status_code=303)
        r.delete_cookie(CONSOLE_COOKIE)
        return r

    # The home page is the dossier picker; the old list is "alle documenten"
    # (console-dossier-home).
    console_dossier.mount(router, session_factory, TEMPLATES, _mag_lezen,
                          _caller)
    console_list.mount(router, session_factory, TEMPLATES, _mag_lezen, _caller)
    console_search.mount(router, session_factory, search_index, TEMPLATES,
                         _mag_lezen, embedder)
    console_topics.mount(router, session_factory, search_index, TEMPLATES,
                         _mag_lezen, _caller, generator)
    # Rollen achter dezelfde poort als de rest van de console. Wie bepaalt wat
    # een rol mag, bepaalt wat iedereen met die rol mag zien.
    console_roles.mount(router, session_factory, TEMPLATES, _mag_beheren, _caller,
                        audit, maintenance=maintenance)
    # Leespoort en niet de beheerpoort: welke tokens er in welke documenten
    # staan is corpuskennis. Wie de lijsten aanpast doet dat in git, niet hier.
    console_feedback.mount(router, session_factory, TEMPLATES, _mag_lezen, _caller)

    @router.get("/documents/{document_id}", response_class=HTMLResponse,
                include_in_schema=False)
    def document(request: Request, document_id: UUID):
        _mag_lezen(request)
        with session_factory() as session:
            row = session.get(DocumentText, document_id)
            doc = session.get(Document, document_id)
            state = current_state(session, document_id) if doc else None
            counts = types_per_document(session).get(document_id, {})
            declared = _declared(session)
            present = {t.upper() for t in counts}
            unbroken = [d for d in declared
                        if not ({t.upper() for t in d["types"]} & present)]
            carried = [d for d in declared
                       if {t.upper() for t in d["types"]} <= present]
            grants, revoked = console_data.grants_for(session, document_id)
            history = console_data.reveal_history(session, document_id)
            pdf = console_pdf.state(session, document_id, console_pdf.current_lists_hash(),
                                    pdf_views=pdf_views)
        from .pii_categories import known_types

        return TEMPLATES.TemplateResponse(request, "document.html", {
            "id": str(document_id), "key": label(doc),
            # De keuzelijst komt uit het typeregister, niet uit een lijstje
            # hier: anders kan iemand straks iets melden dat het systeem niet
            # kent, of andersom.
            "types": known_types(),
            "state": state.value if state else "—",
            "parts": marked(row.anonymized_text if row else ""),
            "missing": row is None, "counts": sorted(counts.items()),
            "unbroken": unbroken, "carried": carried,
            "grants": grants, "revoked": revoked, "history": history,
            "caller": _caller(request), "pdf": pdf})

    @router.get("/combinations", response_class=HTMLResponse,
                include_in_schema=False)
    def combinations_page(request: Request, fout: str = ""):
        _mag_lezen(request)
        with session_factory() as session:
            rows = _declared(session, session)
        return TEMPLATES.TemplateResponse(request, "combinations.html",
                                          {"rows": rows, "fout": fout})

    @router.post("/combinations", include_in_schema=False)
    def declare(request: Request, types: str = Form(...), reason: str = Form("")):
        _mag_lezen(request)
        wanted = sorted({t.strip().upper() for t in re.split(r"[,\s]+", types)
                         if t.strip()})
        try:
            _combinations.parse([{"types": wanted, "reason": reason}])
        except _combinations.CombinationError as exc:
            # Coderen: een reden met een & of een # erin brak anders de
            # querystring. Jinja escapet bij het renderen, dus dit is geen XSS
            # maar een boodschap die halverwege ophoudt.
            from urllib.parse import quote

            return RedirectResponse(
                f"/console/combinations?fout={quote(str(exc))}", status_code=303)
        with session_factory() as session:
            session.merge(DeclaredCombination(
                types="+".join(wanted), reason=reason.strip(),
                declared_by=_caller(request)))
            session.commit()
        return RedirectResponse("/console/combinations", status_code=303)

    def _declared(session, with_reach=None) -> list[dict]:
        out = []
        for row in session.execute(select(DeclaredCombination).order_by(
                DeclaredCombination.created_at)).scalars():
            types = row.types.split("+")
            item = {"types": types, "reason": row.reason, "by": row.declared_by}
            if with_reach is not None:
                item["documents"], item["unobservable"] = reach(with_reach,
                                                                set(types))
            out.append(item)
        return out

    return router
