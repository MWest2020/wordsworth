# SPDX-License-Identifier: MIT
"""Helpers shared by the console-share console tests."""
from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from wordsworth import dossiers
from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.models import DocumentText, GrantRecord
from wordsworth.pipeline import register

KEYS = {"k-mark": "mark", "k-lezer": "lezer", "k-beheer": "beheer",
        "k-ontvanger": "ontvanger"}
FILENAME = "Besluit Jansen van der Berg.pdf"


def _app(session_factory, issuers=("mark",), index=None):
    return TestClient(
        create_app(session_factory=session_factory, api_keys=KEYS,
                   corpus_read_labels=["mark", "lezer", "beheer"],
                   grant_issuer_labels=list(issuers), search_index=index,
                   grant_store_factory=lambda s: PostgresGrantStore(s)),
        follow_redirects=False, base_url="https://testserver")


def _as(c, label):
    c.cookies.clear()
    c.post("/console/login", data={"key": next(k for k, v in KEYS.items() if v == label)})
    return c


def _docs(session_factory, n=2, index=None, topic=None):
    with session_factory() as s:
        dos = dossiers.ensure(s, "gm")
        ids = []
        for i in range(n):
            name = FILENAME if i == 0 else f"{i}.pdf"
            d = register(s, f"documents/{uuid4().hex}", filename=name)
            s.merge(DocumentText(document_id=d.id, anonymized_text="[BSN:aabbccdd]"))
            dossiers.add(s, dos.id, d.id, actor="t")
            if index is not None:
                index.index(str(d.id), "woord", d.object_key, dossiers=[str(dos.id)],
                            topics=[str(topic)] if topic else [])
            ids.append(d.id)
        s.commit()
        return ids


def _grants(session_factory):
    with session_factory() as s:
        return s.execute(select(func.count()).select_from(GrantRecord)).scalar_one()


def _beheerder(session_factory, label="beheer"):
    with session_factory() as s:
        PostgresGrantStore(s).issue(label, [], "t", role="beheerder")
        s.commit()

