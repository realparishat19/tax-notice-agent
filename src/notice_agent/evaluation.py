"""Scoring helpers for the eval scripts. Pure functions, so they are unit-tested."""

from __future__ import annotations

from .models import NoticeFacts


def score_extraction(facts: NoticeFacts, expected: dict) -> dict[str, bool]:
    """Field-by-field comparison with the generator's ground truth."""
    scores = {
        "assessment_year": facts.assessment_year == "2025-26",
        "notice_date": facts.notice_date.isoformat() == expected["notice_date"],
        "din": facts.din.strip() == expected["din"],
    }
    got = {line.item.strip(): (line.taxpayer_amount, line.department_amount) for line in facts.lines}
    for line in expected["lines"]:
        scores[f"line:{line['item']}"] = got.get(line["item"]) == (line["taxpayer_amount"], line["department_amount"])
    return scores
