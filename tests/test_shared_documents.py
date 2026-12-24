# SPDX-License-Identifier: MIT
"""``shared_documents.py``: the one query behind the ``document-read`` gate
and "gedeeld met mij" (share-recipient-read). DB-backed."""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wordsworth import audit, shared_documents
from wordsworth.grants import PostgresGrantStore
from wordsworth.models import Document, Role

NOW = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
_SEQ = 0


def _doc(session, state: str = "extracted") -> Document:
    global _SEQ
    _SEQ += 1
    doc = Document(object_key=f"documents/{_SEQ:08x}" + "0" * 24)
    session.add(doc)
    session.flush()
    audit.append(session, document_id=doc.id, from_state=None, to_state=state,
                 step="test")
    return doc


def _grant(session, document_id, recipient, **kw):
    allowed_types = kw.pop("allowed_types", [])
    actor = kw.pop("actor", "mark")
    return PostgresGrantStore(session).issue(
        recipient, allowed_types, actor, document_id=document_id, **kw)


def test_active_document_grant_is_shared(session):
    doc = _doc(session)
    _grant(session, doc.id, "ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is True


def test_revoked_grant_is_not_shared(session):
    doc = _doc(session)
    grant = _grant(session, doc.id, "ontvanger")
    PostgresGrantStore(session).revoke(grant.grant_id, "mark")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_expired_at_the_boundary_is_false_one_second_earlier_is_true(session):
    doc = _doc(session)
    _grant(session, doc.id, "ontvanger", expires_at=NOW)
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False
    assert shared_documents.is_shared(
        session, "ontvanger", doc.id, NOW - timedelta(seconds=1)) is True


def test_no_document_scope_is_not_a_share(session):
    doc = _doc(session)
    PostgresGrantStore(session).issue("ontvanger", [], "mark", document_id=None)
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_another_document_is_not_shared(session):
    doc = _doc(session)
    other = _doc(session)
    _grant(session, other.id, "ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_another_recipient_is_not_shared(session):
    doc = _doc(session)
    _grant(session, doc.id, "iemand-anders")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_recipient_differing_in_case_is_not_shared(session):
    doc = _doc(session)
    _grant(session, doc.id, "Ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_recipient_that_is_a_prefix_is_not_shared(session):
    doc = _doc(session)
    _grant(session, doc.id, "ontvangers")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_recipient_with_surrounding_whitespace_is_shared(session):
    doc = _doc(session)
    _grant(session, doc.id, "  ontvanger  ")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is True


def test_a_superseded_copy_is_not_shared(session):
    survivor = _doc(session)
    copy = _doc(session)
    copy.superseded_by = survivor.id
    _grant(session, copy.id, "ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", copy.id, NOW) is False


def test_a_deleted_document_is_not_shared(session):
    doc = _doc(session, state="deleted")
    _grant(session, doc.id, "ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_a_role_switched_off_is_not_shared(session):
    doc = _doc(session)
    session.add(Role(name="viewer", allowed_types=[], active=False, created_by="mark"))
    session.flush()
    PostgresGrantStore(session).issue("ontvanger", [], "mark", document_id=doc.id,
                                      role="viewer")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_an_unknown_role_is_not_shared(session):
    doc = _doc(session)
    PostgresGrantStore(session).issue("ontvanger", [], "mark", document_id=doc.id,
                                      role="onbekend")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is False


def test_a_role_switched_back_on_is_shared(session):
    doc = _doc(session)
    session.add(Role(name="viewer", allowed_types=[], active=True, created_by="mark"))
    session.flush()
    PostgresGrantStore(session).issue("ontvanger", [], "mark", document_id=doc.id,
                                      role="viewer")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is True


def test_a_revoked_grant_next_to_a_newer_active_one_is_true(session):
    doc = _doc(session)
    g1 = _grant(session, doc.id, "ontvanger")
    PostgresGrantStore(session).revoke(g1.grant_id, "mark")
    _grant(session, doc.id, "ontvanger")
    session.commit()
    assert shared_documents.is_shared(session, "ontvanger", doc.id, NOW) is True


def test_two_active_grants_are_one_row_in_listing(session):
    doc = _doc(session)
    _grant(session, doc.id, "ontvanger")
    _grant(session, doc.id, "ontvanger", expires_at=NOW + timedelta(days=1))
    session.commit()
    rows = shared_documents.listing(session, "ontvanger", NOW)
    assert len(rows) == 1
    assert rows[0]["document_id"] == str(doc.id)


def test_recipient_decided_in_python_not_sql():
    assert "_is_recipient" in inspect.getsource(shared_documents)


def test_no_func_now_in_shared_documents():
    src = (Path(__file__).parent.parent / "src" / "wordsworth"
          / "shared_documents.py").read_text()
    assert "func.now" not in src


def test_neutral_label_uses_the_content_hash_not_the_filename():
    class _Doc:
        object_key = "documents/0123456789abcdef"
        filename = "jan-jansen-besluit.pdf"

    assert shared_documents.neutral_label(_Doc()) == "document 01234567"


def test_neutral_label_without_a_filename_or_key():
    class _Doc:
        object_key = ""
        filename = None

    assert shared_documents.neutral_label(_Doc()) == "document"
