"""Step 0: what kind of notice is this? Only 143(1) intimations are supported.

Every other notice goes straight to "ask a CA", with its type named so the
person knows what they are holding. Telling someone "I can't help with this one,
and here is why it matters" is a feature, not a failure.

Rules, not a model: the section number printed in the subject line is reliable,
and keyword matching is free and auditable. Patterns are checked in order, so
specific ones come before general ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class NoticeType:
    section: str
    name: str
    supported: bool
    note: str


_TYPES: list[tuple[re.Pattern[str], NoticeType]] = [
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*131", re.I),
        NoticeType("131", "Summons to attend and produce documents", False,
                   "A summons sets a date to appear or produce documents, and missing it can carry a penalty. See a CA or tax lawyer before the date."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*148A?\b", re.I),
        NoticeType("148/148A", "Reassessment (income escaping assessment)", False,
                   "Reassessment notices have strict reply deadlines. See a CA."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*143\s*\(\s*2\s*\)", re.I),
        NoticeType("143(2)", "Scrutiny assessment notice", False, "Your return has been selected for scrutiny. See a CA."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*142\s*\(\s*1\s*\)", re.I),
        NoticeType("142(1)", "Inquiry before assessment", False, "The officer wants information or documents. See a CA."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*139\s*\(\s*9\s*\)", re.I),
        NoticeType("139(9)", "Defective return notice", False, "The return must be corrected within the time given. See a CA."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*(?:270A|271|272A|274)", re.I),
        NoticeType("penalty", "Penalty proceedings", False, "Penalty proceedings need a considered reply. See a CA."),
    ),
    (
        re.compile(r"(?:section|u/s\.?|धारा)\s*143\s*\(\s*1\s*\)", re.I),
        NoticeType("143(1)", "Intimation after processing of return", True, ""),
    ),
]

_UNKNOWN = NoticeType("unknown", "Unrecognised notice", False, "This doesn't look like a 143(1) intimation. See a CA.")


# English titles ("Intimation u/s 143(1)") and Hindi ones ("धारा 143(1) के तहत सूचना").
_TITLE = re.compile(r"^\s*(sub(ject)?\s*[:.]|(notice|intimation|summons)\b.*\b(section|u/s)\b|धारा\s*\d)", re.I)


def classify(text: str) -> NoticeType:
    """Look at the title or subject line first, then the whole text.

    The title matters: a scrutiny notice under 143(2) often *mentions* an earlier
    section 148 notice in its body, so scanning the body first would misfile it.
    """
    title = next((line for line in text.splitlines() if _TITLE.match(line)), "")
    for haystack in (title, text):
        if not haystack:
            continue
        for pattern, kind in _TYPES:
            if pattern.search(haystack):
                return kind
    return _UNKNOWN
