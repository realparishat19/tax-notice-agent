"""The whole agent, end to end: mask -> read -> reconcile -> decide.

Every step except the optional Claude fallback is plain code, so the full
pipeline runs at zero cost.
"""

from __future__ import annotations

from dataclasses import dataclass

from .classify import NoticeType, classify
from .decide import Decision, decide
from .extract import ExtractionError
from .masking import mask
from .models import AIS, TaxReturn
from .reader import ReadResult, read_notice
from .layout import NET
from .reconcile import Finding, reconcile


# The pre-2020 CPC intimation prints a full computation by heads of income instead
# of the six-row summary. Seen once in a real notice; not supported.
OLD_LAYOUT_MARKER = "INCOME TAX COMPUTATION"


@dataclass
class Analysis:
    decision: Decision
    findings: list[Finding]
    read: ReadResult | None
    error: str | None = None
    notice_type: NoticeType | None = None


def analyse(
    notice_text: str,
    tax_return: TaxReturn | None = None,
    ais: AIS | None = None,
    known_values: list[str] | None = None,
    *,
    allow_llm: bool = False,
    client=None,
) -> Analysis:
    masked, _mapping = mask(notice_text, known_values=known_values)
    kind = classify(masked)
    if not kind.supported:
        reason = f"This is a {kind.name} (section {kind.section}), which this agent does not handle. {kind.note}"
        return Analysis(Decision("ask_ca", [reason], 0), [], None, reason, kind)
    if OLD_LAYOUT_MARKER in masked.upper():
        reason = (
            "This is the older, detailed layout of the 143(1) intimation (used for returns up to about AY 2019-20), "
            "which this tool does not read yet. Please see a CA."
        )
        return Analysis(Decision("ask_ca", [reason], 0), [], None, reason, kind)
    try:
        read = read_notice(masked, allow_llm=allow_llm, client=client)
    except ExtractionError as exc:
        reason = f"Could not read the notice reliably, so it was not interpreted. Please see a CA. (Detail: {exc})"
        return Analysis(Decision("ask_ca", [reason], 0), [], None, str(exc), kind)
    if tax_return is not None and read.facts.assessment_year != tax_return.assessment_year:
        reason = f"Notice is for AY {read.facts.assessment_year} but the return is for AY {tax_return.assessment_year}"
        return Analysis(Decision("ask_ca", [reason], 0), [], read, reason)
    findings = reconcile(read.facts, tax_return, ais)
    net = next(line.department_amount for line in read.facts.lines if line.item == NET)
    return Analysis(decide(findings, net), findings, read, notice_type=kind)
