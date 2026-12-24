# SPDX-License-Identifier: MIT
"""#645: the issuer check runs before the form is validated, on every share
route. A non-issuer gets 403 with no body as with a full one (never 422), and
nothing is written; an issuer still gets the form validation."""
from __future__ import annotations

import pytest

from wordsworth.read_gate import gate_of

from console_share_helpers import _app, _counts, _doc, _login  # noqa: F401
from route_inventory import collect_routes

POSTS = ["/console/share", "/console/shares/x/revoke"]
GETS = ["/console/share", "/console/shares", "/console/shares/x"]
SHARE_ROUTES = {("GET", "/console/share"), ("POST", "/console/share"),
                ("GET", "/console/shares"), ("GET", "/console/shares/{share_id}"),
                ("POST", "/console/shares/{share_id}/revoke")}


@pytest.mark.parametrize("path", POSTS)
@pytest.mark.parametrize("with_body", [False, True])
def test_a_non_issuer_gets_403_with_or_without_a_body(session_factory, path,
                                                      with_body):
    doc_id = _doc(session_factory)
    before = _counts(session_factory)
    data = {"document": str(doc_id), "recipient": "x"} if with_body else None
    for label in ("lezer", "beheerder"):
        c = _app(session_factory)
        _login(c, label)
        resp = c.post(path, data=data)
        assert resp.status_code == 403, (label, with_body, resp.text)
    assert _counts(session_factory) == before


@pytest.mark.parametrize("path", GETS)
def test_a_non_issuer_gets_403_on_a_bare_get(session_factory, path):
    c = _app(session_factory)
    _login(c, "lezer")
    assert c.get(path).status_code == 403


def test_an_issuer_without_a_body_still_gets_the_form_validation(session_factory):
    before = _counts(session_factory)
    c = _app(session_factory)
    _login(c, "uitgever")
    assert c.post("/console/share").status_code == 422
    assert c.post("/console/shares/x/revoke").status_code == 404
    assert _counts(session_factory) == before


def test_an_issuer_with_a_body_issues_the_share(session_factory):
    doc_id = _doc(session_factory)
    before = _counts(session_factory)
    c = _app(session_factory)
    _login(c, "uitgever")
    resp = c.post("/console/share",
                  data={"document": str(doc_id), "recipient": "ontvanger"})
    assert resp.status_code == 303
    assert _counts(session_factory) != before


def test_every_share_route_declares_the_issuer_gate(session_factory):
    """Declared, not called from the body: so GateFirst runs it before the
    form is read, and a test can see it without a request."""
    routes = collect_routes(_app(session_factory).app)
    assert SHARE_ROUTES <= set(routes)
    for key in SHARE_ROUTES:
        assert gate_of(routes[key].route) == "grant-admin", key
