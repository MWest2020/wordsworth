# SPDX-License-Identifier: MIT
"""``auth.authorize_document_read`` — pure, no database (share-recipient-read)."""
from __future__ import annotations

from wordsworth.auth import authorize_document_read


def test_on_the_list_admits_regardless_of_shared():
    assert authorize_document_read("lezer", ["lezer"], shared=False) is True
    assert authorize_document_read("lezer", ["lezer"], shared=True) is True


def test_off_the_list_and_shared_admits():
    assert authorize_document_read("ontvanger", ["lezer"], shared=True) is True


def test_off_the_list_and_not_shared_denies():
    assert authorize_document_read("derde", ["lezer"], shared=False) is False


def test_no_caller_denies_even_when_shared():
    # Fail-closed: without a caller `shared` cannot carry a real grant.
    assert authorize_document_read(None, ["lezer"], shared=True) is False


def test_empty_list_admits_everyone_whatever_shared_says():
    assert authorize_document_read("derde", [], shared=False) is True
    assert authorize_document_read(None, [], shared=False) is True
