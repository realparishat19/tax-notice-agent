"""Extraction tests run with a fake client: no network, no API key, no cost."""

from types import SimpleNamespace

import pytest

from notice_agent.extract import ExtractedLine, ExtractedNotice, ExtractionError, check_consistency, extract_notice
from notice_agent.masking import mask
from notice_agent.synthetic import generate


class FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            parsed_output=self.parsed,
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
        )


def fake_client(parsed, stop_reason="end_turn"):
    return SimpleNamespace(messages=FakeMessages(parsed, stop_reason))


@pytest.fixture(scope="module")
def case():
    return generate(seed=2026)[0]


def perfect_extraction(case) -> ExtractedNotice:
    e = case.expected
    return ExtractedNotice(
        assessment_year="2025-26",
        notice_date=e["notice_date"],
        din=e["din"],
        lines=[ExtractedLine(**line) for line in e["lines"]],
    )


def test_correct_extraction_passes_and_reports_cost(case):
    client = fake_client(perfect_extraction(case))
    result = extract_notice("masked text", client=client, model="claude-opus-5-5")
    assert result.facts.din == case.expected["din"]
    assert len(result.facts.mismatched_lines) == len(case.expected["differing_items"])
    # 1200 * $4/M + 300 * $20/M = $0.0108
    assert result.usage.cost_usd == pytest.approx(0.0108)


def test_only_masked_text_reaches_the_model(case):
    masked, _ = mask(case.notice_text, known_values=[case.profile["name"], case.profile["address"]])
    client = fake_client(perfect_extraction(case))
    extract_notice(masked, client=client)
    sent = str(client.messages.calls[0])
    for value in (case.profile["pan"], case.profile["name"], case.profile["email"]):
        assert value not in sent


def test_a_misread_digit_is_caught(case):
    raw = perfect_extraction(case)
    raw.lines[1].department_amount += 9000  # "87,570" misread as "96,570"
    with pytest.raises(ExtractionError, match="gross total income"):
        extract_notice("x", client=fake_client(raw))


def test_missing_rows_are_caught(case):
    raw = perfect_extraction(case)
    raw.lines = raw.lines[:4]
    with pytest.raises(ExtractionError, match="missing rows"):
        extract_notice("x", client=fake_client(raw))


def test_bad_date_is_caught(case):
    raw = perfect_extraction(case)
    raw.notice_date = "08/12/2025"
    with pytest.raises(ExtractionError, match="validation"):
        extract_notice("x", client=fake_client(raw))


def test_refusal_or_truncation_is_an_error_not_a_guess(case):
    for stop in ("refusal", "max_tokens"):
        with pytest.raises(ExtractionError, match=stop):
            extract_notice("x", client=fake_client(None, stop_reason=stop))


def test_all_50_ground_truth_notices_pass_consistency():
    for c in generate(seed=2026):
        facts = extract_notice("x", client=fake_client(perfect_extraction(c))).facts
        assert check_consistency(facts) == [], c.case_id


def test_score_extraction_flags_the_wrong_line(case):
    from notice_agent.evaluation import score_extraction

    raw = perfect_extraction(case)
    facts = extract_notice("x", client=fake_client(raw)).facts
    assert all(score_extraction(facts, case.expected).values())
    facts.lines[0].taxpayer_amount += 10
    wrong = [k for k, ok in score_extraction(facts, case.expected).items() if not ok]
    assert wrong == ["line:Income from Salaries"]
