# SPDX-License-Identifier: MIT
"""console-share, tasks.md 3: the recipient can open what the result page
lists. End to end: an issuer shares a dossier from the console, the links are
collected from the result page, and each is requested **as the recipient**
(on no read list): 200. After the issuer revokes the share: 403 on each.

One document has a box map (ingested and processed, so the result page links
its redacted PDF), one has none (only its document page is linked). Fails
without `share-recipient-read`: the recipient would get 403 before revoke."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from wordsworth.api import create_app
from wordsworth.grants import PostgresGrantStore
from wordsworth.keys import InMemoryKeyProvider
from wordsworth.mapping_store import PostgresMappingStore
from wordsworth.models import Dossier, DossierDocument
from wordsworth.pipeline import ingest, process
from wordsworth.pseudonymizer import Pseudonymizer

from console_share_helpers import _doc

KEYS = {"s3cret-uitgever": "uitgever", "s3cret-ontvanger": "ontvanger"}
_LINK = re.compile(r'href="(/console/documents/[^"]+|/documents/[^"]+)"')


def _client(session_factory, mem_store, kp):
    return TestClient(
        create_app(session_factory=session_factory, store=mem_store,
                   key_provider=kp, api_keys=KEYS,
                   corpus_read_labels=["lezer"],
                   grant_issuer_labels=["uitgever"],
                   grant_store_factory=lambda s: PostgresGrantStore(s)),
        follow_redirects=False, base_url="https://testserver")


def _login(c, key):
    assert c.post("/console/login", data={"key": key}).status_code == 303


def test_recipient_opens_every_result_link_and_gets_403_after_revoke(
        session_factory, mem_store, mem_index, fake_embedder,
        born_digital_pii_pdf):
    kp = InMemoryKeyProvider()
    with session_factory() as s:
        processed = ingest(s, mem_store, born_digital_pii_pdf)
        s.commit()
        process(s, processed.id, mem_store,
                anonymizer=Pseudonymizer(kp, PostgresMappingStore(s)),
                search_index=mem_index, embedder=fake_embedder,
                key_provider=kp, mapping_store=PostgresMappingStore(s))
        s.commit()
        processed_id = processed.id
    bare_id = _doc(session_factory, "zonder-boxmap.pdf")
    with session_factory() as s:
        ds = Dossier(name="dossier-ontvanger")
        s.add(ds)
        s.flush()
        s.add_all([DossierDocument(dossier_id=ds.id, document_id=processed_id),
                  DossierDocument(dossier_id=ds.id, document_id=bare_id)])
        s.commit()

    issuer = _client(session_factory, mem_store, kp)
    _login(issuer, "s3cret-uitgever")
    resp = issuer.post("/console/share", data={"dossier": "dossier-ontvanger",
                                               "recipient": "ontvanger"})
    assert resp.status_code == 303, resp.text
    result_url = resp.headers["location"]
    links = sorted(set(_LINK.findall(issuer.get(result_url).text)))
    assert links == sorted([f"/console/documents/{processed_id}",
                            f"/console/documents/{bare_id}",
                            f"/documents/{processed_id}/redacted.pdf"])

    recipient = _client(session_factory, mem_store, kp)
    _login(recipient, "s3cret-ontvanger")
    for link in links:
        got = recipient.get(link)
        assert got.status_code == 200, (link, got.status_code, got.text[:200])
    assert recipient.get(f"{result_url}").status_code == 403  # not his page

    assert issuer.post(f"{result_url}/revoke").status_code == 303
    for link in links:
        assert recipient.get(link).status_code == 403, link
