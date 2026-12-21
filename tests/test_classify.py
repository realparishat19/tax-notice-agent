"""Notice-type routing. Texts here are short made-up snippets, not real notices."""

import pytest

from notice_agent.classify import classify
from notice_agent.pipeline import analyse
from notice_agent.synthetic import generate

SUMMONS = """OFFICE OF THE ASSISTANT DIRECTOR OF INCOME TAX, INVESTIGATION
PAN: ABCPX1234Z   Assessment Year:   DIN & Notice No: ITBA/INV/F/131/2022-23/1000000000(1)
Sub: SUMMONS TO ASSESSEE/ WITNESS UNDER SECTION 131(1A) OF THE INCOME TAX ACT, 1961.
...a penalty of Rs. 10,000/- may be imposed upon you under section 272A(1)(c)..."""


@pytest.mark.parametrize(
    "text,section,supported",
    [
        (SUMMONS, "131", False),
        ("Subject: Notice under section 148A(b) of the Income-tax Act", "148/148A", False),
        ("Subject: Notice under Section 143(2)", "143(2)", False),
        ("Subject: Notice u/s 139(9) - defective return", "139(9)", False),
        ("Subject: Intimation under section 143(1) of the Income-tax Act, 1961", "143(1)", True),
        ("Electricity bill for November", "unknown", False),
    ],
)
def test_classify(text, section, supported):
    kind = classify(text)
    assert (kind.section, kind.supported) == (section, supported)


def test_summons_subject_wins_over_penalty_mention_in_body():
    assert classify(SUMMONS).section == "131"


def test_unsupported_notice_goes_to_ca_without_reading_numbers():
    case = generate(seed=2026)[0]
    result = analyse(SUMMONS, case.tax_return, case.ais)
    assert result.decision.action == "ask_ca"
    assert result.read is None and result.findings == []
    assert "Summons" in result.decision.reasons[0]


def test_every_synthetic_intimation_is_supported():
    for case in generate(seed=2026):
        assert classify(case.notice_text).supported, case.case_id
