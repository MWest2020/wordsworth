# SPDX-License-Identifier: MIT
"""Two kinds of caller, one list of names (an-address-is-not-a-key-label, #530).

A caller is a key's label (`console`, `cli`) or a person's address from a
signed assertion. The read list, the issuer list and a grant's recipient hold
both kinds side by side and compare plain strings, so the two may never be able
to spell the same name. What tells them apart is the shape: a person is always
an address, and next to an identity provider a key label never is.
"""
from __future__ import annotations


def is_address(name: str) -> bool:
    """Whether ``name`` has the shape ``local@domain``: one ``@`` with something
    on both sides, and no whitespace, control character or comma (the label
    lists are comma-separated). Deliberately no more than that: whether the
    address exists and is his is the provider's to verify, and a stricter
    pattern would lock out people with an unusual but valid one."""
    local, at, domain = name.partition("@")
    return (bool(local and at and domain) and "@" not in domain and "," not in name
            and name.isprintable() and not any(c.isspace() for c in name))


def refuse_address_labels(keys: dict[str, str]) -> None:
    """Refuse to start with a key labelled as an address while an identity
    provider names callers by address: that key's holder and that person would
    be one caller, in the lists, in the grants and in the audit trail. Raises
    instead of dropping the key, so nobody finds out by a silent 401. Names
    the label, never the key."""
    wrong = sorted({label for label in keys.values() if is_address(label)})
    if wrong:
        raise ValueError(
            f"WORDSWORTH_API_KEYS: label(s) {wrong} look like an address; with an "
            "identity provider configured an address names a person, not a key. "
            "Give the key a label without '@'")
