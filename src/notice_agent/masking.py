"""Mask personal identifiers before any text leaves this machine.

Design choices (each one is a trade-off worth defending):

* Masking is done with rules, not a model. Sending text to a model to find PII
  would leak the PII we are trying to protect.
* The same value always gets the same token ("[PAN_1]"), so Claude can still see
  that two mentions refer to the same thing.
* Aadhaar numbers must pass the Verhoeff checksum UIDAI uses. That stops us from
  masking ordinary 12-digit numbers, such as acknowledgement numbers.
* Bank account numbers have no fixed format, so we only mask a long digit run
  when an account keyword ("A/c", "account no") sits just before it.
* Rupee amounts use Indian commas (1,23,45,678) and are never matched, because
  every digit pattern below refuses to start or end next to a comma or digit.
* Names and addresses have no reliable pattern. The caller passes them in as
  ``known_values`` (from the user's own profile) and we mask them literally.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# PAN: 5 letters, 4 digits, 1 letter. Case-insensitive because the PDF password
# is the PAN in lowercase followed by the date of birth (e.g. abcde1234e01012000),
# so the right edge may touch digits but never another letter.
_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{5}\d{4}[A-Za-z](?![A-Za-z])")

# Aadhaar: 12 digits, first digit 2-9, optionally grouped 4-4-4 by space or hyphen.
_AADHAAR = re.compile(r"(?<![\d,])[2-9]\d{3}([ -]?)\d{4}\1\d{4}(?![\d,])")

# Account number: 9-18 digits right after an account keyword.
_ACCOUNT = re.compile(
    r"(?P<label>\b(?:a/c|acct|account)(?:\s*(?:no\.?|number|#))?\s*[:\-]?\s*)"
    r"(?P<number>\d{9,18})(?![\d,])",
    re.IGNORECASE,
)

# Indian mobile: optional +91 / 0 prefix, 10 digits starting 6-9. It must stand
# alone: a digit run inside a reference like "CPC/2526/G22/7814055142" (the
# notice's DIN) is an identifier we need, not a phone number.
_MOBILE = re.compile(r"(?<![\w/,.\-])(?:\+91[ -]?|0)?[6-9]\d{9}(?![\w/,])")

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Verhoeff checksum tables (used by UIDAI for Aadhaar).
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(number: str) -> bool:
    """True if the digit string passes the Verhoeff checksum."""
    check = 0
    for i, digit in enumerate(reversed(number)):
        check = _D[check][_P[i % 8][int(digit)]]
    return check == 0


@dataclass
class _Masker:
    mapping: dict[str, str] = field(default_factory=dict)  # token -> original
    _seen: dict[tuple[str, str], str] = field(default_factory=dict)  # (kind, normalised) -> token
    _counts: dict[str, int] = field(default_factory=dict)

    def token(self, kind: str, original: str, normalised: str) -> str:
        key = (kind, normalised)
        if key not in self._seen:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            tok = f"[{kind}_{self._counts[kind]}]"
            self._seen[key] = tok
            self.mapping[tok] = original
        return self._seen[key]


def mask(text: str, known_values: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """Replace personal identifiers with tokens.

    Returns the masked text and a token -> original mapping. Keep the mapping on
    the server; it is what lets you put real values back into a draft.
    """
    m = _Masker()

    # Known values first (longest first, so "Priya Sharma" wins over "Priya").
    for value in sorted({v.strip() for v in known_values or [] if v.strip()}, key=len, reverse=True):
        pattern = re.compile(re.escape(value), re.IGNORECASE)
        text = pattern.sub(lambda mt: m.token("NAME", mt.group(0), value.lower()), text)

    text = _EMAIL.sub(lambda mt: m.token("EMAIL", mt.group(0), mt.group(0).lower()), text)

    def _pan(mt: re.Match[str]) -> str:
        return m.token("PAN", mt.group(0), mt.group(0).upper())

    text = _PAN.sub(_pan, text)

    def _aadhaar(mt: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", mt.group(0))
        if not verhoeff_valid(digits):
            return mt.group(0)
        return m.token("AADHAAR", mt.group(0), digits)

    text = _AADHAAR.sub(_aadhaar, text)

    def _account(mt: re.Match[str]) -> str:
        number = mt.group("number")
        return mt.group("label") + m.token("ACCOUNT", number, number)

    text = _ACCOUNT.sub(_account, text)

    def _mobile(mt: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", mt.group(0))[-10:]
        return m.token("MOBILE", mt.group(0), digits)

    text = _MOBILE.sub(_mobile, text)

    return text, m.mapping


def unmask(text: str, mapping: dict[str, str]) -> str:
    """Put original values back. Only ever run this on the server, never in a prompt."""
    for tok, original in mapping.items():
        text = text.replace(tok, original)
    return text
