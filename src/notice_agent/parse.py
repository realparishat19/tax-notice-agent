"""Read a CPC 143(1) intimation with plain code. Free, instant and predictable.

The layout comes from a real CPC intimation: a header line with PAN, AY, Ack
No. and DIN, a banner saying "Refund" or "Demand", and a six-row summary table
(row number, label, taxpayer figure, department figure). When the text doesn't
match, we raise ParseError and the caller may fall back to Claude.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from .layout import FEE, NET, PAID, TAX, TOTAL, canonical_item
from .models import NoticeFacts, NoticeLine

_ROW = re.compile(r"^\s*0?\d\s+(?P<label>.*?\D)\s+(?P<tp>[\d,]+)\s+(?P<dept>[\d,]+)\s*$")
_DIN = re.compile(r"\bDIN\s*:?\s*(?P<din>CPC/[A-Z0-9/]{4,40})(?![A-Za-z0-9/])", re.IGNORECASE)
_DATE = re.compile(r"Intimation\s+Order\s+Date\s*:?\s*(?P<date>\d{2}/\d{2}/\d{4})", re.IGNORECASE)
_AY = re.compile(r"\bA\.?Y\.?\s*:?\s*(?P<ay>\d{4}-\d{2})\b", re.IGNORECASE)
_BANNER = re.compile(r"You have a (?P<kind>Refund|Demand)|No Demand\s*/\s*No Refund", re.IGNORECASE)


class ParseError(Exception):
    """The text doesn't have the expected layout. Not a product failure: fall back."""


def _amount(text: str) -> int:
    return int(text.replace(",", ""))


def build_facts(ay: str, notice_date: date, din: str, kind: str, printed_rows: list[tuple[str, int, int]]) -> NoticeFacts:
    """Turn rows as printed into canonical NoticeFacts. Shared by the parser and the Claude reader.

    ``kind`` is "refund", "demand" or "none", from the banner. The table prints
    refund and demand as positive numbers. Department sign comes from the banner;
    taxpayer sign from that column's own tax + fee - paid, since the row label
    only describes the department's result.
    """
    rows: dict[str, tuple[int, int]] = {}
    for label, tp, dept in printed_rows:
        if item := canonical_item(label):
            rows[item] = (tp, dept)
    missing = [f"row '{item}'" for item in (TOTAL, TAX, FEE, PAID, NET) if item not in rows]
    if missing:
        raise ParseError(f"could not find: {', '.join(missing)}")

    kind = kind.lower()
    dept_net = rows[NET][1] if kind == "demand" else -rows[NET][1]
    tp_net = rows[NET][0] if rows[TAX][0] + rows[FEE][0] - rows[PAID][0] > 0 else -rows[NET][0]
    rows[NET] = (tp_net, dept_net)
    try:
        return NoticeFacts(
            assessment_year=ay,
            notice_date=notice_date,
            din=din,
            lines=[NoticeLine(item=item, taxpayer_amount=tp, department_amount=dept) for item, (tp, dept) in rows.items()],
        )
    except ValueError as exc:  # pydantic ValidationError is a ValueError
        raise ParseError(str(exc)) from exc


def parse_notice(text: str) -> NoticeFacts:
    din, when, ay, banner = _DIN.search(text), _DATE.search(text), _AY.search(text), _BANNER.search(text)
    missing = [
        name
        for name, found in (("DIN", din), ("order date", when), ("assessment year", ay), ("refund/demand banner", banner))
        if not found
    ]
    if missing:
        raise ParseError(f"could not find: {', '.join(missing)}")
    printed = [(m["label"], _amount(m["tp"]), _amount(m["dept"])) for m in map(_ROW.match, text.splitlines()) if m]
    return build_facts(
        ay["ay"],
        datetime.strptime(when["date"], "%d/%m/%Y").date(),
        din["din"],
        banner["kind"] or "none",
        printed,
    )
