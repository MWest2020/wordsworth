# SPDX-License-Identifier: MIT
"""Helpers shared by the console-share console tests."""
from __future__ import annotations


from fastapi.testclient import TestClient
from sqlalchemy import select

from wordsworth import audit
from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.key_audit_pg import PostgresKeyLifecycleAudit
from wordsworth.models import Document, GrantRecord
from wordsworth.search_index import SearchUnavailable

KEYS = {"s3cret-uitgever": "uitgever", "s3cret-lezer": "lezer",
       "s3cret-beheerder": "beheerder"}


class BrokenIndex:
    def documents_in(self, dossier_id, limit=10000):
        raise SearchUnavailable("opensearch weg")


def _app(session_factory, **overrides):
    kwargs = dict(
        session_factory=session_factory, api_keys=KEYS,
        corpus_read_labels=["lezer"], grant_issuer_labels=["uitgever"],
        grant_store_factory=lambda s: PostgresGrantStore(s))
    kwargs.update(overrides)
    return TestClient(create_app(**kwargs), follow_redirects=False,
                      base_url="https://testserver")


def _login(c, label):
    key = next(k for k, v in KEYS.items() if v == label)
    c.post("/console/login", data={"key": key})


def _doc(session_factory, filename=None, state="registered"):
    with session_factory() as s:
        d = Document(object_key=f"documents/{filename or 'x'}" + "0" * 24,
                    filename=filename)
        s.add(d)
        s.flush()
        audit.append(s, document_id=d.id, from_state=None, to_state=state,
                    step="register")
        s.commit()
        return d.id


def _counts(session_factory):
    with session_factory() as s:
        grants = len(s.execute(select(GrantRecord)).scalars().all())
        events = len(PostgresKeyLifecycleAudit(s).events())
    return grants, events

