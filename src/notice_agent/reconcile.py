"""Step 4: explain each difference using the taxpayer's own records. All code, no model.

The CPC intimation only shows a summary (total income, tax, interest and fee,
taxes paid, net). So we work backwards: which combination of known causes,
found in the return and the AIS, accounts for each difference *exactly*
(within Rs 10 rounding)? Anything we can't account for is "unexplained", which
later sends the case to "ask a CA". A near-match is how a confident wrong
answer gets in, so near is not good enough.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Literal

from .layout import FEE, NET, PAID, ROUNDING_TOLERANCE, TAX, TOTAL
from .models import AIS, NoticeFacts, TaxReturn
from .tax import allowed_deductions, tax_on_total_income

FindingCause = Literal[
    "interest_missing",
    "tds_mismatch",
    "deduction_disallowed",
    "arithmetic_error",
    "rounding",
    "unexplained_income",
    "department_tax_mismatch",
    "records_needed",
    "rules_not_encoded",
    "unexplained",
]

UNRESOLVED: set[str] = {"unexplained_income", "department_tax_mismatch", "records_needed", "rules_not_encoded", "unexplained"}

# Tax rules are encoded for this year only (see tax.py).
RULES_AY = "2025-26"


@dataclass
class Finding:
    cause: FindingCause
    item: str
    amount: int  # department minus taxpayer for that row
    evidence: list[str] = field(default_factory=list)


def _close(a: int, b: int) -> bool:
    return abs(a - b) <= ROUNDING_TOLERANCE


def reconcile(facts: NoticeFacts, tax_return: TaxReturn | None, ais: AIS | None) -> list[Finding]:
    rows = {line.item: (line.taxpayer_amount, line.department_amount) for line in facts.lines}
    diff = {item: dept - tp for item, (tp, dept) in rows.items()}
    findings: list[Finding] = []

    # Rows that differ by more than rounding.
    real = {item for item in (TOTAL, TAX, FEE, PAID) if not _close(diff[item], 0)}
    for item in (TOTAL, TAX, FEE, PAID):
        if diff[item] and item not in real:
            findings.append(Finding("rounding", item, diff[item], [f"Differs by Rs {abs(diff[item])}, within Rs {ROUNDING_TOLERANCE} rounding"]))
    if not real:
        return findings

    if tax_return is None or ais is None:
        findings.append(Finding("records_needed", ", ".join(sorted(real)), 0, ["Upload the filed return and AIS to check these changes"]))
        return findings

    regime = tax_return.regime
    interest_tds = 0

    # Total income: find the set of known causes that adds up to the change.
    if TOTAL in real:
        candidates: dict[str, tuple[int, list[str]]] = {}
        ais_interest = ais.total("savings_interest", "deposit_interest")
        missing_interest = ais_interest - tax_return.interest_income
        if missing_interest > 0:
            missing_entries = [e for e in ais.entries if e.category != "salary"]
            ev = [f"AIS reports {e.category.replace('_', ' ')} of {e.amount} from {e.reported_by}" for e in missing_entries]
            ev.append(f"Return declared interest of {tax_return.interest_income}; AIS total is {ais_interest}")
            candidates["interest_missing"] = (missing_interest, ev)
        claimed = tax_return.deduction_80c + tax_return.deduction_80d
        allowed = allowed_deductions(regime, tax_return.deduction_80c, tax_return.deduction_80d)
        if claimed > allowed:
            why = (
                "Chapter VI-A deductions such as 80C/80D are not allowed in the new regime"
                if regime == "new"
                else f"80C is capped at 1,50,000 and 80D at 25,000; claimed 80C {tax_return.deduction_80c}, 80D {tax_return.deduction_80d}"
            )
            candidates["deduction_disallowed"] = (claimed - allowed, [why])

        match = None
        for size in range(1, len(candidates) + 1):
            for combo in combinations(candidates, size):
                if _close(sum(candidates[c][0] for c in combo), diff[TOTAL]):
                    match = combo
                    break
            if match:
                break
        if match:
            for cause in match:
                findings.append(Finding(cause, TOTAL, candidates[cause][0], candidates[cause][1]))  # type: ignore[arg-type]
            if "interest_missing" in match and tax_return.tds_claimed < ais.total_tds:
                interest_tds = sum(e.tds for e in ais.entries if e.category != "salary")
        else:
            findings.append(
                Finding("unexplained_income", TOTAL, diff[TOTAL], [f"No combination of AIS items or deduction rules adds up to {diff[TOTAL]}"])
            )

    # Taxes paid.
    if PAID in real:
        expected_dept_paid = ais.total_tds + tax_return.self_assessment_tax
        if not _close(rows[PAID][1], expected_dept_paid):
            findings.append(Finding("unexplained", PAID, diff[PAID], [f"AIS TDS plus self-assessment tax is {expected_dept_paid}"]))
        elif interest_tds and _close(diff[PAID], interest_tds):
            pass  # TDS on the forgotten interest, now credited: part of interest_missing
        elif diff[PAID] < 0:
            findings.append(
                Finding(
                    "tds_mismatch",
                    PAID,
                    diff[PAID],
                    [f"Return claims TDS of {tax_return.tds_claimed}; AIS shows only {ais.total_tds}", "Check Form 16 against what the deductor reported"],
                )
            )
        else:
            findings.append(Finding("unexplained", PAID, diff[PAID], ["Department credits more tax paid than the return claimed"]))

    if FEE in real:
        findings.append(Finding("unexplained", FEE, diff[FEE], ["Interest or fee under 234A/B/C/F changed; not modelled"]))

    # Tax: needs the rules for this year.
    if TAX in real:
        if facts.assessment_year != RULES_AY:
            findings.append(Finding("rules_not_encoded", TAX, diff[TAX], [f"Tax rules are encoded for AY {RULES_AY} only"]))
        else:
            expected = tax_on_total_income(rows[TOTAL][1], regime)
            if not _close(rows[TAX][1], expected):
                findings.append(
                    Finding("department_tax_mismatch", TAX, diff[TAX], [f"Tax on total income {rows[TOTAL][1]} should be {expected}, notice says {rows[TAX][1]}"])
                )
            elif TOTAL not in real:
                findings.append(
                    Finding("arithmetic_error", TAX, diff[TAX], [f"Correct tax on total income {rows[TOTAL][1]} is {expected}; return said {rows[TAX][0]}"])
                )
    return findings
