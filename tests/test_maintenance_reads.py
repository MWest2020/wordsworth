# SPDX-License-Identifier: MIT
"""Maintenance refuses a paused write before its body is read, and every
replica follows without a restart (key-service-cutover-maintenance-gate,
task 3). DB-backed: needs a real Postgres (session_factory fixture)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

import inventory_app
from wordsworth import maintenance

PDF = {"files": ("a.pdf", b"%PDF-1.4 not really", "application/pdf")}


@pytest.fixture
def forms_read(monkeypatch) -> list:
    """One entry per `Request.form()` call (test_ingest_gate.py's technique):
    an empty list means the upload was never parsed."""
    calls: list = []
    original = Request.form

    def counting(self, *a, **kw):
        calls.append(self.url.path)
        return original(self, *a, **kw)

    monkeypatch.setattr(Request, "form", counting)
    return calls


def _switch_on(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()


def _switch_off(session_factory) -> None:
    with session_factory() as s:
        maintenance.switch_off(s, actor="test")
        s.commit()


def test_the_refusal_comes_before_the_body_is_read(session_factory, forms_read):
    _switch_on(session_factory)
    client = TestClient(inventory_app.full_app(session_factory=session_factory))

    resp = client.post("/ingest", files=PDF, params={"dossier": "zaak"},
                       headers={"X-API-Key": "klezer"})

    assert resp.status_code == 503
    assert forms_read == []


def test_replicas_follow_switch_on_and_off_without_a_restart(session_factory):
    one = TestClient(inventory_app.full_app(session_factory=session_factory))
    two = TestClient(inventory_app.full_app(session_factory=session_factory))

    _switch_on(session_factory)
    for client in (one, two):
        resp = client.post("/reprocess", headers={"X-API-Key": "klezer"})
        assert resp.status_code == 503

    _switch_off(session_factory)
    for client in (one, two):
        resp = client.post("/reprocess", json={}, headers={"X-API-Key": "klezer"})
        assert resp.status_code == 200, resp.text
