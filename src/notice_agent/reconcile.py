"""Step 4: explain each difference using the taxpayer's own records. All code, no model.

For every row where the department disagrees with the return, we look for
evidence in the AIS or in the tax rules that accounts for it *exactly*. A
difference we can't account for to the rupee is reported as unexplained,
which later sends the case to "ask a CA". Exactness is the point: a near-match
is how a confident wrong answer gets in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .models import AIS, NoticeFacts, TaxReturn
from .tax import STANDARD_DEDUCTION, allowed_deductions, tax_on_total_income

FindingCause = Literal[
    "interest_missing",
    "tds_mismatch",
    "deduction_disallowed",
    "arithmetic_error",
    "unexplained_income",
    "salary_conflict",
    "department_tax_mismatch",
    "unexplained",
]

UNRESOLVED: set[str] = {"unexplained_income", "salary_conflict", "department_tax_mismatch", "unexplained"}

SALARY, OTHER, GTI, DED, TOTAL = (
    "Income from Salaries",
    "Income from Other Sources",
    "Gross Total Income",
    "Deductions under Chapter VI-A",
    "Total Income",
)
TAX, TDS, SAT, NET = (
    "Tax payable (after rebate, incl. cess)",
    "Tax Deducted at Source (TDS)",
    "Self-assessment tax paid",
    "Net amount payable / (refundable)",
)


@dataclass
class Finding:
    cause: FindingCause
    item: str
    amount: int  # department minus taxpayer for that row
    evidence: list[str] = field(default_factory=list)


def _rows(facts: NoticeFacts) -> dict[str, tuple[int, int]]:
    return {line.item: (line.taxpayer_amount, line.department_amount) for line in facts.lines}


def reconcile(facts: NoticeFacts, tax_return: TaxReturn, ais: AIS) -> list[Finding]:
    rows = _rows(facts)
    findings: list[Finding] = []
    regime = tax_return.regime
    interest_explained_tds = 0

    # Salary
    tp, dept = rows[SALARY]
    if tp != dept:
        ais_salary = max(ais.total("salary") - STANDARD_DEDUCTION[regime], 0)
        cause = "salary_conflict" if dept != ais_salary else "unexplained"
        findings.append(Finding(cause, SALARY, dept - tp, [f"AIS salary after standard deduction is {ais_salary}"]))

    # Other sources (interest)
    tp, dept = rows[OTHER]
    if tp != dept:
        ais_interest = ais.total("savings_interest", "deposit_interest")
        if dept == ais_interest:
            missing = [e for e in ais.entries if e.category != "salary"]
            declared = tax_return.interest_income
            evidence = [f"AIS reports {e.category.replace('_', ' ')} of {e.amount} from {e.reported_by}" for e in missing]
            evidence.append(f"Return declared interest of {declared}; AIS total is {ais_interest}")
            findings.append(Finding("interest_missing", OTHER, dept - tp, evidence))
            # TDS on the forgotten interest is credited back to the taxpayer.
            interest_explained_tds = sum(e.tds for e in missing) if tax_return.tds_claimed < ais.total_tds else 0
        else:
            findings.append(
                Finding("unexplained_income", OTHER, dept - tp, [f"Department figure {dept} does not match AIS interest {ais_interest}"])
            )

    # Deductions
    tp, dept = rows[DED]
    if tp != dept:
        allowed = allowed_deductions(regime, tax_return.deduction_80c, tax_return.deduction_80d)
        if dept == allowed:
            why = (
                "Chapter VI-A deductions such as 80C/80D are not allowed in the new regime"
                if regime == "new"
                else f"80C is capped at 1,50,000 and 80D at 25,000; claimed 80C {tax_return.deduction_80c}, 80D {tax_return.deduction_80d}"
            )
            findings.append(Finding("deduction_disallowed", DED, dept - tp, [why]))
        else:
            findings.append(Finding("unexplained", DED, dept - tp, [f"Allowed deductions by the rules would be {allowed}"]))

    # TDS
    tp, dept = rows[TDS]
    if tp != dept:
        if dept == ais.total_tds and dept - tp == interest_explained_tds:
            pass  # already part of interest_missing: TDS on the forgotten deposit interest
        elif dept == ais.total_tds and dept < tp:
            findings.append(
                Finding(
                    "tds_mismatch",
                    TDS,
                    dept - tp,
                    [f"Return claims TDS of {tp}; AIS shows only {dept}", "Check Form 16 against what the deductor reported"],
                )
            )
        else:
            findings.append(Finding("unexplained", TDS, dept - tp, [f"AIS TDS total is {ais.total_tds}"]))

    # The department's own tax must follow from its own total income.
    dept_total, dept_tax = rows[TOTAL][1], rows[TAX][1]
    expected_tax = tax_on_total_income(dept_total, regime)
    if dept_tax != expected_tax:
        findings.append(
            Finding("department_tax_mismatch", TAX, 0, [f"Tax on total income {dept_total} should be {expected_tax}, notice says {dept_tax}"])
        )

    # Same income, different tax: the taxpayer's own arithmetic.
    tp_tax = rows[TAX][0]
    incomes_equal = all(rows[k][0] == rows[k][1] for k in (SALARY, OTHER, DED, TOTAL))
    if incomes_equal and tp_tax != dept_tax and dept_tax == expected_tax:
        findings.append(
            Finding("arithmetic_error", TAX, dept_tax - tp_tax, [f"Correct tax on total income {dept_total} is {expected_tax}; return said {tp_tax}"])
        )

    if not findings and any(a != b for a, b in rows.values()):
        findings.append(Finding("unexplained", NET, rows[NET][1] - rows[NET][0], ["Rows differ but no rule explains it"]))
    return findings
