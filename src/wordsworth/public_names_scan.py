# SPDX-License-Identifier: MIT
"""Where values stand in a document, found once per document
(public-names-are-not-pii): the occurrences of every guarded value, and the
spans of every address. The guard then looks at each occurrence with a bisect
instead of a regex over the whole text, so its cost stays linear."""
from __future__ import annotations

import bisect
import re


def addresses_pattern(text: str, values):
    """Spans of the address values, each value on its own (a shorter address
    inside a longer one is kept): (starts, ends, running max of ends)."""
    spans = sorted({sp for v in {v for v in values if v}
                    for sp in (m.span() for m in re.finditer(re.escape(v), text))})
    if not spans:
        return None
    run, best = [], -1
    for _, e in spans:
        best = max(best, e)
        run.append(best)
    return [b for b, _ in spans], sorted(e for _, e in spans), run


def near_address(text: str, m: re.Match, addresses) -> bool:
    """Inside an address, right after one (`, te`, `in`, line breaks), or an
    address within 60 characters after."""
    starts, ends, run = addresses
    i = bisect.bisect_right(starts, m.start()) - 1
    if i >= 0 and run[i] >= m.end():
        return True                                   # the place is part of one
    lo = bisect.bisect_left(ends, m.start() - 40)
    for e in ends[lo:bisect.bisect_right(ends, m.start())]:
        if re.fullmatch(r"[\s,()\-]*(?:(?i:te|in)\s+)?", text[e:m.start()]):
            return True
    j = bisect.bisect_left(starts, m.end())
    return j < len(starts) and starts[j] - m.end() <= 60


def occurrences(text: str, values) -> dict[str, list[re.Match]]:
    """Whole-word, case-insensitive occurrences per value (casefolded), in one
    pass; a value inside a longer one (`Bergen`) gets a pass of its own."""
    cores = sorted({v.strip(" .,;:()\"") for v in values} - {""}, key=len, reverse=True)
    out: dict[str, list[re.Match]] = {c.casefold(): [] for c in cores}
    if not cores:
        return out
    alt = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, cores)) + r")(?!\w)", re.IGNORECASE)
    for m in alt.finditer(text):
        out.setdefault(m.group(0).casefold(), []).append(m)
    folded = {c.casefold() for c in cores}
    for c in cores:
        if any(c.casefold() in o and c.casefold() != o for o in folded):
            out[c.casefold()] = list(re.finditer(r"(?<!\w)" + re.escape(c) + r"(?!\w)",
                                                 text, re.IGNORECASE))
    return out
