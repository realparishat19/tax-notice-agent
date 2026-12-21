from datetime import date

import pytest
from pydantic import ValidationError

from notice_agent.models import NoticeFacts, NoticeLine


def make_facts(**overrides):
    data = {
        "assessment_year": "2025-26",
        "notice_date": date(2026, 11, 20),
        "din": "CPC/2526/A1/123456789",
        "lines": [
            {"item": "Income from salary", "taxpayer_amount": 900000, "department_amount": 900000},
            {"item": "Income from other sources", "taxpayer_amount": 12000, "department_amount": 40000},
        ],
    }
    data.update(overrides)
    return NoticeFacts(**data)


def test_difference_is_department_minus_taxpayer():
    line = NoticeLine(item="Income from other sources", taxpayer_amount=12000, department_amount=40000)
    assert line.difference == 28000


def test_mismatched_lines_skips_matching_rows():
    facts = make_facts()
    assert [line.item for line in facts.mismatched_lines] == ["Income from other sources"]


def test_amounts_must_be_whole_rupees():
    with pytest.raises(ValidationError):
        NoticeLine(item="Tax payable", taxpayer_amount=100.5, department_amount=100)


@pytest.mark.parametrize("bad", ["2025", "2025-2026", "2025-27", "AY 2025-26", ""])
def test_bad_assessment_year_is_rejected(bad):
    with pytest.raises(ValidationError):
        make_facts(assessment_year=bad)


def test_assessment_year_across_century():
    assert make_facts(assessment_year="2099-00").assessment_year == "2099-00"


def test_difference_is_in_serialised_output():
    dumped = make_facts().model_dump()
    assert dumped["lines"][1]["difference"] == 28000
