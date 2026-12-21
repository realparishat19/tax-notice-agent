"""The whole agent, end to end: mask -> read -> reconcile -> decide.

Every step except the optional Claude fallback is plain code, so the full
pipeline runs at zero cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .classify import NoticeType, classify
from .decide import Decision, decide
from .extract import ExtractionError
from .guard import clean, suspicious_text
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
    warnings: list[str] = field(default_factory=list)


def analyse(
    notice_text: str,
    tax_return: TaxReturn | None = None,
    ais: AIS | None = None,
    known_values: list[str] | None = None,
    *,
    allow_llm: bool = False,
    client=None,
) -> Analysis:
    warnings = _warnings(notice_text)
    notice_text, _ = clean(notice_text)
    masked, _mapping = mask(notice_text, known_values=known_values)
    kind = classify(masked)
    if not kind.supported:
        reason = f"This is a {kind.name} (section {kind.section}), which this agent does not handle. {kind.note}"
        return _with(warnings, Analysis(Decision("ask_ca", [reason], 0), [], None, reason, kind))
    if OLD_LAYOUT_MARKER in masked.upper():
        reason = (
            "This is the older, detailed layout of the 143(1) intimation (used for returns up to about AY 2019-20), "
            "which this tool does not read yet. Please see a CA."
        )
        return _with(warnings, Analysis(Decision("ask_ca", [reason], 0), [], None, reason, kind))
    try:
        read = read_notice(masked, allow_llm=allow_llm, client=client)
    except ExtractionError as exc:
        reason = f"Could not read the notice reliably, so it was not interpreted. Please see a CA. (Detail: {exc})"
        return _with(warnings, Analysis(Decision("ask_ca", [reason], 0), [], None, str(exc), kind))
    if tax_return is not None and read.facts.assessment_year != tax_return.assessment_year:
        reason = f"Notice is for AY {read.facts.assessment_year} but the return is for AY {tax_return.assessment_year}"
        return _with(warnings, Analysis(Decision("ask_ca", [reason], 0), [], read, reason, kind))
    findings = reconcile(read.facts, tax_return, ais)
    net = next(line.department_amount for line in read.facts.lines if line.item == NET)
    return _with(warnings, Analysis(decide(findings, net), findings, read, notice_type=kind))


SUSPICIOUS_WARNING = (
    "This notice contains text addressed to an AI ({found}). A real CPC intimation never does, so it may be fake "
    "or altered. Check it on the e-Filing portal with 'Authenticate notice/order issued by ITD' and its DIN before acting. "
    "The recommendation below was made by fixed rules and was not changed by that text."
)


def _warnings(text: str) -> list[str]:
    out = []
    found = suspicious_text(text)
    if found:
        out.append(SUSPICIOUS_WARNING.format(found="; ".join(f'"{x}"' for x in found[:3])))
    _, hidden = clean(text)
    if hidden:
        out.append(f"The notice contained {hidden} invisible character(s), which were removed before reading.")
    return out


def _with(warnings: list[str], a: Analysis) -> Analysis:
    a.warnings = list(warnings)
    return a
