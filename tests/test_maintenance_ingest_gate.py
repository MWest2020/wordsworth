# SPDX-License-Identifier: MIT
"""The maintenance refusal comes before the upload is read
(key-service-cutover-maintenance), using `test_ingest_gate.py`'s technique:
`Request.form()` is counted, and a refused upload never calls it.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from wordsworth import maintenance
from wordsworth.anonymizer import DeterministicAnonymizer
from wordsworth.api import create_app
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.search_index import InMemoryIndex

PDF = {"files": ("a.pdf", b"%PDF-1.4 not really", "application/pdf")}


@pytest.fixture
def forms_read(monkeypatch) -> list:
    calls: list = []
    original = Request.form

    def counting(self, *a, **kw):
        calls.append(self.url.path)
        return original(self, *a, **kw)

    monkeypatch.setattr(Request, "form", counting)
    return calls


def test_an_ingest_upload_in_maintenance_is_refused_with_its_body_unread(
        session_factory, forms_read, fake_embedder):
    with session_factory() as s:
        maintenance.switch_on(s, actor="test")
        s.commit()
    app = create_app(session_factory=session_factory, store=InMemoryObjectStore(),
                     search_index=InMemoryIndex(), embedder=fake_embedder,
                     anonymizer=DeterministicAnonymizer(), rate_limiters={})
    client = TestClient(app, raise_server_exceptions=False)

    resp = client.post("/ingest", files=PDF, params={"dossier": "zaak"})

    assert resp.status_code == 503
    assert resp.headers["Retry-After"] == "60"
    assert forms_read == []
