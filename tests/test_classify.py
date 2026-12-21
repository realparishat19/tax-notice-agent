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


SCRUTINY = """Notice under section 143(2) read with section 147 of the Income-tax Act, 1961
DIN: ITBA/AST/S/143(2)/2021-22/1000000000(1)   Date: 16/02/2022   Assessment Year: 2015-16
Why are you getting this communication?
1. You are receiving this communication in continuation of earlier notice under section 148 of the Income-tax Act ..."""


def test_scrutiny_title_wins_over_earlier_148_mentioned_in_body():
    # Found with a real notice: the body cites section 148, the title says 143(2).
    assert classify(SCRUTINY).section == "143(2)"


HINDI_INTIMATION = """धारा 143(1) के तहत सूचना
केंद्रीकृत प्रसंस्करण केंद्र
निर्धारण वर्ष 2021-22 के लिए आपके केस में मांग निर्धारित की गई है
01 कराधान विकल्प 115BAC No No
02 आय का विवरण कुल आय 10,00,000 10,00,000"""


def test_hindi_143_1_title_is_recognised():
    assert classify(HINDI_INTIMATION).section == "143(1)"


def test_hindi_notice_fails_safe_without_claude():
    # The parser only knows the English layout: it must refuse, not guess.
    result = analyse(HINDI_INTIMATION)
    assert result.decision.action == "ask_ca"
    assert result.read is None
    assert "could not read" in result.decision.reasons[0].lower()


OLD_LAYOUT = """CENTRALIZED PROCESSING CENTER
INTIMATION U/S 143(1) OF THE INCOME TAX ACT, 1961
A.Y. 2019-20  ITR Type ITR-1 ORIGINAL  Date of Order 21-09-2019
INCOME TAX COMPUTATION (IN RUPEES)
1 HEADS OF INCOME (i) GROSS SALARY 5,00,000 5,00,000"""


def test_old_detailed_layout_is_recognised_and_declined_by_name():
    result = analyse(OLD_LAYOUT)
    assert result.notice_type.section == "143(1)"
    assert result.decision.action == "ask_ca"
    assert "older, detailed layout" in result.decision.reasons[0]
