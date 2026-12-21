"""Income-tax computation for individuals, AY 2025-26 (FY 2024-25).

Scope on purpose: resident individuals under 60, salary and interest income only,
total income below Rs 50 lakh (so no surcharge). Anything outside this is not
computed here and must go to "ask a CA".

Rules encoded (verify against incometaxindia.gov.in before relying on them):
- New regime (section 115BAC): standard deduction 75,000; slabs 0-3L nil,
  3-7L 5%, 7-10L 10%, 10-12L 15%, 12-15L 20%, above 15L 30%; rebate u/s 87A
  makes tax nil up to 7L total income, with marginal relief just above 7L.
  Chapter VI-A deductions such as 80C and 80D are not allowed.
- Old regime: standard deduction 50,000; slabs 0-2.5L nil, 2.5-5L 5%,
  5-10L 20%, above 10L 30%; rebate up to 12,500 when total income <= 5L;
  80C capped at 1,50,000 and 80D (self, under 60) at 25,000.
- Health and education cess 4%. Total income and tax rounded to the nearest
  multiple of 10 (sections 288A and 288B).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Regime = Literal["new", "old"]

STANDARD_DEDUCTION = {"new": 75_000, "old": 50_000}
CAP_80C = 150_000
CAP_80D = 25_000
CESS_RATE = 0.04

_SLABS: dict[str, list[tuple[int, float]]] = {
    # (upper limit of slab, rate); last slab has no upper limit
    "new": [(300_000, 0.0), (700_000, 0.05), (1_000_000, 0.10), (1_200_000, 0.15), (1_500_000, 0.20), (10**12, 0.30)],
    "old": [(250_000, 0.0), (500_000, 0.05), (1_000_000, 0.20), (10**12, 0.30)],
}
_REBATE_LIMIT = {"new": 700_000, "old": 500_000}
_REBATE_MAX = {"new": 25_000, "old": 12_500}


def round_to_ten(amount: float) -> int:
    """Nearest multiple of 10, with 5 rounding up (sections 288A/288B)."""
    return int((amount + 5) // 10 * 10)


def slab_tax(total_income: int, regime: Regime) -> float:
    tax, lower = 0.0, 0
    for upper, rate in _SLABS[regime]:
        if total_income > lower:
            tax += (min(total_income, upper) - lower) * rate
        lower = upper
    return tax


def rebate_87a(total_income: int, tax: float, regime: Regime) -> float:
    if total_income <= _REBATE_LIMIT[regime]:
        return min(tax, _REBATE_MAX[regime])
    if regime == "new":
        # Marginal relief: tax can't exceed the income above 7 lakh.
        excess = total_income - _REBATE_LIMIT["new"]
        if tax > excess:
            return tax - excess
    return 0.0


def allowed_deductions(regime: Regime, claimed_80c: int, claimed_80d: int) -> int:
    if regime == "new":
        return 0
    return min(claimed_80c, CAP_80C) + min(claimed_80d, CAP_80D)


@dataclass(frozen=True)
class Computation:
    income_from_salary: int
    income_from_other_sources: int
    gross_total_income: int
    deductions: int
    total_income: int
    tax_before_rebate: int
    rebate: int
    cess: int
    tax_payable: int


def compute(
    regime: Regime,
    gross_salary: int,
    other_income: int,
    deductions: int,
) -> Computation:
    """Tax for the given figures. ``deductions`` is used as given; apply caps before calling."""
    salary = max(gross_salary - STANDARD_DEDUCTION[regime], 0)
    gti = salary + other_income
    total_income = round_to_ten(max(gti - deductions, 0))
    before = slab_tax(total_income, regime)
    rebate = rebate_87a(total_income, before, regime)
    after_rebate = before - rebate
    cess = after_rebate * CESS_RATE
    return Computation(
        income_from_salary=salary,
        income_from_other_sources=other_income,
        gross_total_income=gti,
        deductions=deductions,
        total_income=total_income,
        tax_before_rebate=round(before),
        rebate=round(rebate),
        cess=round(cess),
        tax_payable=round_to_ten(after_rebate + cess),
    )


def tax_on_total_income(total_income: int, regime: Regime) -> int:
    """Tax payable (after rebate, incl. cess) for an already-computed total income."""
    before = slab_tax(total_income, regime)
    after_rebate = before - rebate_87a(total_income, before, regime)
    return round_to_ten(after_rebate * (1 + CESS_RATE))
