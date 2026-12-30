# SPDX-License-Identifier: MIT
"""A key label and an address never name the same caller
(an-address-is-not-a-key-label, #530): through the application, with real
signatures, on the read list, the issuer list and at startup."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from inventory_app import full_app
from test_access_identity import (AUD, VERIFIER as CLOUDFLARE, _jwks, _key, _token)
from wordsworth.access_identity import Identity, Verifier
from wordsworth.caller_kinds import is_address

ISSUER = "https://iam.westerweel.work/realms/westerweel"
OIDC = Verifier.oidc(ISSUER, "wordsworth", jwks_url=f"{ISSUER}/certs")
PERSON = "lezer@example.org"


@pytest.fixture(scope="module")
def key():
    return _key()


def _client(key, verifier):
    app = full_app(access_verifier=verifier, rate_limiters={},
                   corpus_read_labels=["lezer", PERSON],
                   grant_issuer_labels=["uitgever", PERSON])
    for m in app.user_middleware:
        if m.cls.__name__ == "ApiKeyAuthMiddleware":    # no network for the keys
            m.kwargs["identity"] = Identity(verifier, fetch=lambda url: _jwks(key))
    return TestClient(app, raise_server_exceptions=False)


def _bearer(key, verifier, email) -> dict:
    claims = (dict(aud=["wordsworth"], iss=ISSUER, email_verified=True)
              if verifier is OIDC else dict(aud=[AUD]))
    return {"Authorization":
            f"Bearer {_token(key, exp=time.time() + 3600, email=email, **claims)}"}


@pytest.mark.parametrize("verifier", [OIDC, CLOUDFLARE], ids=["oidc", "access"])
@pytest.mark.parametrize("path,label", [("/export/ranking.csv?query=x", "lezer"),
                                        ("/roles", "uitgever")],
                         ids=["read list", "issuer list"])
def test_a_token_naming_a_key_label_is_nobody(key, verifier, path, label):
    """Signed, verified, for this application: and still not that key's caller."""
    client = _client(key, verifier)
    assert client.get(path, headers=_bearer(key, verifier, label)).status_code == 401
    # the instrument: the same token naming a listed address is let in
    ok = client.get(path, headers=_bearer(key, verifier, PERSON))
    assert ok.status_code not in (401, 403)


def test_the_key_itself_still_works_beside_such_a_token(key):
    headers = {**_bearer(key, OIDC, "lezer"), "X-API-Key": "klezer"}
    resp = _client(key, OIDC).get("/export/ranking.csv?query=x", headers=headers)
    assert resp.status_code == 200


@pytest.mark.parametrize("name", [
    "mark@westerweel.work", "a.b+c@sub.example.org", "o'neil@example.org",
    "jörg@example.org", "admin@localhost"])
def test_an_address(name):
    assert is_address(name)


@pytest.mark.parametrize("name", [
    "", "console", "cli", "onbekend", "@", "console@", "@example.org", "a@b@c",
    "a@b,console", " a@b", "a@b ", "a b@c", "a@b\n", "a\x00@b", "a@b\u200b"])
def test_not_an_address(name):
    assert not is_address(name)


def test_a_key_labelled_as_an_address_refuses_to_start_beside_a_provider():
    with pytest.raises(ValueError, match="lezer@example.org") as exc:
        full_app(access_verifier=OIDC, api_keys={"geheime-sleutel": PERSON})
    assert "geheime-sleutel" not in str(exc.value)


def test_without_a_provider_a_key_label_may_look_like_an_address():
    """Nobody else can bear the name there, so nothing changes."""
    client = TestClient(full_app(api_keys={"k": PERSON}, corpus_read_labels=[PERSON]))
    assert client.get("/export/ranking.csv?query=x",
                      headers={"X-API-Key": "k"}).status_code == 200
