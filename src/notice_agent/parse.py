"""Read a 143(1) notice with plain code. Free, instant and predictable.

The comparison table in an intimation has a fixed shape: a row number, a label,
then two amounts. When the text matches that shape we don't need a model at all.
When it doesn't (a scan, a new layout, a different notice type) we raise
ParseError and the caller can fall back to Claude.

Honest limit: the synthetic notices were rendered by our own generator, so this
parser fitting them proves little on its own. It must be checked against real
notice text (see the plan for Day 6) before anyone relies on it.
"""

from __future__ import annotations

import re
from datetime import datetime

from .models import NoticeFacts, NoticeLine

_ROW = re.compile(r"^\s*\d{1,2}\.\s+(?P<label>.+?)\s{2,}(?P<tp>-?[\d,]+)\s+(?P<dept>-?[\d,]+)\s*$")
_DIN = re.compile(r"\bDIN\s*:\s*(?P<din>\S+)", re.IGNORECASE)
_DATE = re.compile(r"^\s*Date\s*:\s*(?P<date>\d{2}/\d{2}/\d{4})", re.IGNORECASE | re.MULTILINE)
_AY = re.compile(r"Assessment\s+Year\s*:\s*(?P<ay>\d{4}-\d{2})", re.IGNORECASE)


class ParseError(Exception):
    """The text doesn't have the expected layout. Not a failure of the product: fall back."""


def _amount(text: str) -> int:
    return int(text.replace(",", ""))


def parse_notice(text: str) -> NoticeFacts:
    din, when, ay = _DIN.search(text), _DATE.search(text), _AY.search(text)
    lines = [
        NoticeLine(item=m["label"].strip(), taxpayer_amount=_amount(m["tp"]), department_amount=_amount(m["dept"]))
        for m in (_ROW.match(row) for row in text.splitlines())
        if m
    ]
    missing = [name for name, found in (("DIN", din), ("date", when), ("assessment year", ay), ("table rows", lines)) if not found]
    if missing:
        raise ParseError(f"could not find: {', '.join(missing)}")
    return NoticeFacts(
        assessment_year=ay["ay"],
        notice_date=datetime.strptime(when["date"], "%d/%m/%Y").date(),
        din=din["din"],
        lines=lines,
    )
