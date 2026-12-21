"""The summary table of a CPC 143(1) intimation, as the portal PDF shows it.

Learned from a real notice (Dec 21): the first page has six rows, not a full
computation. We keep one canonical label per row so the parser, Claude and the
reconciler all speak the same language.

The refund/demand row is stored as one signed number: positive = demand
(you owe), negative = refund (you get money back).
"""

from __future__ import annotations

TOTAL = "Total Income"
TAX = "Tax Liability after relief"
FEE = "Total Interest and Fee"
PAID = "Total Taxes Paid"
NET = "Net payable (+demand / -refund)"
CANONICAL = [TOTAL, TAX, FEE, PAID, NET]

# Differences up to this size are treated as rounding (sections 288A/288B round to Rs 10).
ROUNDING_TOLERANCE = 10


def canonical_item(label: str) -> str | None:
    """Map a printed row label to its canonical name, or None if it isn't one we use."""
    low = label.lower()
    if "taxation option" in low or "115bac" in low:
        return None
    if "total income" in low:
        return TOTAL
    if "tax liability" in low:
        return TAX
    if "interest and fee" in low or "interest & fee" in low:
        return FEE
    if "taxes paid" in low or "pre-paid" in low or "prepaid" in low:
        return PAID
    if "refund" in low or "demand" in low:
        return NET
    return None
