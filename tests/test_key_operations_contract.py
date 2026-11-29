# SPDX-License-Identifier: MIT
"""design.md "Tests" and "What the contract does not compare": one module,
parametrised over both `KeyOperations` drivers (the `driver` fixture
below), asserting only what both sides agree on. Equal tokens ACROSS the
two drivers are the pin test's (`test_key_operations_pin.py`); this module
asserts each side against itself."""
from __future__ import annotations

import pytest

from key_operations_fixtures import (build_driver, new_document,
                                     pseudonymise_and_link_inprocess)
from wordsworth.key_operations import (DeletionResult, DoesNotOpen, InvalidPurpose,
                                       Item, OPEN_PURPOSES, UnknownObject)
from wordsworth.key_operations_service import ServiceKeyOperations
from wordsworth.keyservice.api_open import PURPOSES as SERVICE_PURPOSES
from wordsworth.object_store import ObjectMissingError


@pytest.fixture(params=["inprocess", "service"])
def driver(request, session_factory, keyservice_database_url, keyservice_session_factory):
    return build_driver(request.param, session_factory, keyservice_database_url,
                        keyservice_session_factory)


def test_open_purposes_matches_the_service():
    assert OPEN_PURPOSES == SERVICE_PURPOSES


def test_service_driver_exposes_only_the_three_operations():
    public = {name for name in dir(ServiceKeyOperations) if not name.startswith("_")}
    assert public == {"pseudonymise", "open_original", "delete_document"}


def test_pseudonymise_returns_one_token_per_item_in_order_with_repeats_equal(
        driver, session_factory):
    document_id = new_document(session_factory)
    items = [Item("PERSON", "Jan Jansen"), Item("EMAIL", "jan@example.com"),
             Item("PERSON", "Jan Jansen")]
    with session_factory() as session:
        tokens = driver.factory(session).pseudonymise(document_id, "acme", items)
        # Not committed: the in-process driver leaves linking the mapping
        # rows to the caller (design.md "Transaction contract"), and a
        # commit without that raises `UnwrittenMappings` -- the token
        # values themselves need no commit.
        session.rollback()
    assert len(tokens) == 3
    assert tokens[0] == tokens[2]
    assert tokens[0] != tokens[1]


def test_open_original_returns_the_original_plaintext(driver, session_factory):
    document_id = new_document(session_factory)
    data = b"plaintext bytes"
    driver.seal(document_id, "documents/a", data)
    with session_factory() as session:
        result = driver.factory(session).open_original(document_id, "documents/a", "process")
    assert result == data


def test_open_original_missing_object_raises_object_missing(driver, session_factory):
    document_id = new_document(session_factory)
    with session_factory() as session:
        with pytest.raises(ObjectMissingError):
            driver.factory(session).open_original(document_id, "documents/ghost", "process")


def test_open_original_bytes_without_a_key_row_raises_unknown_object(driver, session_factory):
    document_id = new_document(session_factory)
    driver.objects.put("documents/orphan", b"bytes with no key row")
    with session_factory() as session:
        with pytest.raises(UnknownObject):
            driver.factory(session).open_original(document_id, "documents/orphan", "process")


def test_open_original_of_another_documents_object_raises_unknown_object(
        driver, session_factory):
    doc_a = new_document(session_factory)
    doc_b = new_document(session_factory)
    driver.seal(doc_a, "documents/a", b"plaintext bytes")
    with session_factory() as session:
        with pytest.raises(UnknownObject):
            driver.factory(session).open_original(doc_b, "documents/a", "process")


def test_open_original_tampered_sealed_bytes_raises_does_not_open(driver, session_factory):
    document_id = new_document(session_factory)
    driver.seal(document_id, "documents/a", b"plaintext bytes")
    tampered = bytearray(driver.objects.get_raw("documents/a"))
    tampered[-1] ^= 0x01
    driver.objects.put("documents/a", bytes(tampered))
    with session_factory() as session:
        with pytest.raises(DoesNotOpen):
            driver.factory(session).open_original(document_id, "documents/a", "process")


def test_open_original_unsealed_bytes_under_a_key_row_raises_does_not_open(
        driver, session_factory):
    document_id = new_document(session_factory)
    driver.seal(document_id, "documents/a", b"plaintext bytes")
    driver.objects.put("documents/a", b"not actually sealed")
    with session_factory() as session:
        with pytest.raises(DoesNotOpen):
            driver.factory(session).open_original(document_id, "documents/a", "process")


def test_open_original_invalid_purpose_reads_and_sends_nothing(driver, session_factory):
    # The object key is never stored on either side: if the driver read or
    # sent anything before checking the purpose, it would raise
    # ObjectMissingError (or a 404/connection attempt) instead.
    document_id = new_document(session_factory)
    with session_factory() as session:
        with pytest.raises(InvalidPurpose):
            driver.factory(session).open_original(
                document_id, "documents/never-stored", "nonsense")


def test_delete_document_counts_a_sealed_original_and_linked_tokens(driver, session_factory):
    document_id = new_document(session_factory)
    driver.seal(document_id, "documents/a", b"plaintext bytes")
    if driver.name == "inprocess":
        pseudonymise_and_link_inprocess(
            session_factory, driver.factory, document_id, "acme",
            [Item("PERSON", "Jan Jansen")])
    else:
        with session_factory() as session:
            driver.factory(session).pseudonymise(
                document_id, "acme", [Item("PERSON", "Jan Jansen")])

    with session_factory() as session:
        result = driver.factory(session).delete_document(document_id)
        session.commit()
    assert result == DeletionResult(keys=1, tokens=1, mappings=1, grants=0)
