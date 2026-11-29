# SPDX-License-Identifier: MIT
"""Shared setup for the ``key_operations`` contract, transaction,
service-refusal and pin tests (design.md "Tests"): building both drivers'
factories, and sealing the same plaintext through each side's own path so
open/delete assertions compare like with like. Plain functions, not pytest
fixtures (the pattern of ``race_setup.py``/``shred_setup.py``): a fixture
imported by name into a test module and then also used as a parameter name
there reads, to a linter, as redefining an unused import. Not under
``tests/keyservice/``: its autouse ``no_wordsworth_config`` fixture poisons
``wordsworth.config.settings``, and these tests drive wordsworth's side
too."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from wordsworth import pseudonym_registry
from wordsworth.document_keys import DocumentKeys
from wordsworth.key_operations_inprocess import InProcessKeyOperations
from wordsworth.key_operations_service import ServiceKeyOperations
from wordsworth.keys import DurableKeyProvider
from wordsworth.keyservice import db as keyservice_db
from wordsworth.keyservice import serve as keyservice_serve
from wordsworth.object_store import InMemoryObjectStore
from wordsworth.originals_store import OriginalsStore
from wordsworth.pipeline import register
from wordsworth.transit import FakeTransit, SessionFactoryKeyVaultStore

#: The service-side label for the one calling-service token every client
#: built here carries.
SERVICE_TOKEN = "tok"
SERVICE_CALLER = "wordsworth"


def inprocess_key_provider(session_factory):
    """The `DurableKeyProvider` `serve.py` builds in reversible mode, over a
    `SessionFactoryKeyVaultStore` backed by wordsworth's own test
    database -- so the pin test can copy its `key_vault` rows onto the
    service's."""
    return DurableKeyProvider(SessionFactoryKeyVaultStore(session_factory), FakeTransit())


def inprocess_originals():
    return OriginalsStore(InMemoryObjectStore(), DocumentKeys(lambda kek: FakeTransit()))


def inprocess_factory(session_factory):
    """`(factory, originals)`: a `KeyOperationsFactory` for the in-process
    driver, and the `OriginalsStore` it reads/writes through (so a caller
    can seal onto it or inspect its plain object store)."""
    key_provider = inprocess_key_provider(session_factory)
    originals = inprocess_originals()

    def factory(session):
        return InProcessKeyOperations(session, key_provider, originals)
    return factory, originals


def service_app(keyservice_database_url, keyservice_session_factory):
    """The key service's FastAPI app, over its own engine. Takes
    `keyservice_session_factory` (otherwise unused here) only so the caller
    is forced to resolve it -- its schema reset-and-init -- before this
    builds an app over the same database with a second engine."""
    engine = keyservice_db.make_engine(keyservice_database_url)
    return keyservice_serve.create_app(
        engine, service_tokens={SERVICE_TOKEN: SERVICE_CALLER},
        transit_for=lambda kek: FakeTransit())


def service_client(app):
    # Without entering the context manager: the lifespan's refuse-to-start
    # checks (which compare against WORDSWORTH_DATABASE_URL) never run, and
    # the engine passed to create_app is used as-is.
    return TestClient(app, headers={"Authorization": f"Bearer {SERVICE_TOKEN}"})


def service_factory(keyservice_database_url, keyservice_session_factory):
    """`(factory, client, objects)`: a `KeyOperationsFactory` for the
    service driver, its `TestClient`, and the plain object store it reads
    sealed bytes from."""
    client = service_client(service_app(keyservice_database_url, keyservice_session_factory))
    objects = InMemoryObjectStore()

    def factory(session):
        return ServiceKeyOperations(client, objects)
    return factory, client, objects


def new_document(session_factory, domain: str = "acme") -> uuid.UUID:
    """A fresh wordsworth ``documents`` row, as a caller has before it calls
    `pseudonymise` or `open_original`."""
    with session_factory() as session:
        doc = register(session, f"documents/{uuid.uuid4().hex}", domain=domain)
        session.commit()
        return doc.id


def seal_inprocess(session_factory, originals, document_id, object_key, data: bytes) -> None:
    """Seal ``data`` in-process under ``object_key``, as a caller's write
    path does."""
    with session_factory() as session:
        originals.put_original(session, document_id, object_key, data)
        session.commit()


def seal_service(client, objects, document_id, object_key, data: bytes,
                 domain: str = "acme") -> None:
    """Seal ``data`` through the service's own ``/seal`` route, and copy the
    returned sealed bytes onto the plain object store the service driver
    reads from (``put`` stores bytes as given)."""
    resp = client.post(
        f"/v1/originals/{document_id}/seal",
        params={"domain": domain, "object_key": object_key}, content=data)
    assert resp.status_code == 200, resp.text
    objects.put(object_key, resp.content)


def pseudonymise_and_link_inprocess(session_factory, factory, document_id, domain, items):
    """`pseudonymise` in-process and link the tokens, as a caller does
    (`pseudonym_registry.link`, design.md "Transaction contract")."""
    with session_factory() as session:
        ops = factory(session)
        tokens = ops.pseudonymise(document_id, domain, items)
        pseudonym_registry.link(session, document_id, " ".join(tokens))
        session.commit()
    return tokens


class DriverHandle:
    """Both drivers behind one small facade, for the contract tests
    parametrised over them: `.factory` (`session -> KeyOperations`),
    `.objects` (the plain store to pre-seed an `UnknownObject`/tamper case
    on), and `.seal` (seals through this driver's own path)."""

    def __init__(self, name, factory, objects, seal):
        self.name = name
        self.factory = factory
        self.objects = objects
        self.seal = seal


def build_driver(name, session_factory, keyservice_database_url, keyservice_session_factory):
    """The named driver (`"inprocess"` or `"service"`) as a `DriverHandle`."""
    if name == "inprocess":
        factory, originals = inprocess_factory(session_factory)

        def seal(document_id, object_key, data):
            seal_inprocess(session_factory, originals, document_id, object_key, data)
        return DriverHandle("inprocess", factory, originals.objects, seal)

    factory, client, objects = service_factory(keyservice_database_url, keyservice_session_factory)

    def seal(document_id, object_key, data):
        seal_service(client, objects, document_id, object_key, data)
    return DriverHandle("service", factory, objects, seal)
