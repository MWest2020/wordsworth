# SPDX-License-Identifier: MIT
"""Every refusal `shares.share` makes happens before the first write, and
never names a document by its raw UUID or filename (console-share-service,
task 1)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from share_helpers import doc, dossier, key_audit, store
from wordsworth import roles
from wordsworth.models import GrantRecord
from wordsworth.shares import DOCUMENT, DOSSIER, TOPIC, Scope, ShareError, share

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)
PAST = datetime.now(timezone.utc) - timedelta(days=1)
NAIVE = datetime(2026, 1, 1)
UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _counts(session):
    grants = len(session.execute(select(GrantRecord)).scalars().all())
    return grants, len(key_audit(session).events())


def _base(session):
    return dict(scope=Scope(DOCUMENT, doc(session).id), recipient="ontvanger",
               ppl=1, expires_at=FUTURE, actor="mark")


def _switched_off_role(session):
    name = f"role-{uuid.uuid4().hex[:8]}"
    audit = key_audit(session)
    roles.create(session, name, ["PERSON"], actor="mark", audit=audit)
    roles.deactivate(session, name, actor="mark", reason="test", audit=audit)
    return name


CASES = {
    "empty_recipient": lambda s: {**_base(s), "recipient": "  "},
    "neither_ppl_nor_role": lambda s: {**_base(s), "ppl": None, "role": None},
    "both_ppl_and_role": lambda s: {**_base(s), "ppl": 1, "role": "hr"},
    "ppl_4": lambda s: {**_base(s), "ppl": 4},
    "unknown_role": lambda s: {**_base(s), "ppl": None, "role": "onbekend"},
    "role_switched_off": lambda s: {**_base(s), "ppl": None,
                                    "role": _switched_off_role(s)},
    "role_beheerder": lambda s: {**_base(s), "ppl": None, "role": roles.ADMIN},
    "expiry_missing": lambda s: {**_base(s), "expires_at": None},
    "expiry_naive": lambda s: {**_base(s), "expires_at": NAIVE},
    "expiry_past": lambda s: {**_base(s), "expires_at": PAST},
    "unknown_document": lambda s: {**_base(s), "scope": Scope(DOCUMENT, uuid.uuid4())},
    "unknown_topic": lambda s: {**_base(s), "scope": Scope(TOPIC, uuid.uuid4())},
    "unknown_dossier": lambda s: {**_base(s), "scope": Scope(DOSSIER, uuid.uuid4())},
    "document_not_live": lambda s: {**_base(s),
                                    "scope": Scope(DOCUMENT, doc(s, state="deleted").id)},
    "dossier_no_live_document": lambda s: {**_base(s),
                                           "scope": Scope(DOSSIER, dossier(s).id)},
}


@pytest.mark.parametrize("name", CASES)
def test_refused_before_any_write(session, name):
    kwargs = CASES[name](session)
    before = _counts(session)
    with pytest.raises(ShareError):
        share(session, store(session), key_audit(session), **kwargs)
    assert _counts(session) == before


@pytest.mark.parametrize("name", CASES)
def test_refusal_message_never_shows_a_raw_uuid(session, name):
    kwargs = CASES[name](session)
    with pytest.raises(ShareError) as exc:
        share(session, store(session), key_audit(session), **kwargs)
    assert not UUID_RE.search(str(exc.value)), str(exc.value)


def test_document_scope_refusal_names_the_document_by_hash_not_filename(session):
    d = doc(session, state="deleted", filename="jan-jansen-uittreksel.pdf")
    before = _counts(session)
    with pytest.raises(ShareError) as exc:
        share(session, store(session), key_audit(session), Scope(DOCUMENT, d.id),
             "ontvanger", ppl=1, expires_at=FUTURE, actor="mark")
    message = str(exc.value)
    assert _counts(session) == before
    assert "jan-jansen" not in message
    assert not UUID_RE.search(message)
    assert re.search(r"document [0-9a-f]{8}", message), message
