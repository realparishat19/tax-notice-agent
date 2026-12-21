"""End-to-end and unit tests for reading, reconciling and deciding. All free."""

from types import SimpleNamespace

import pytest

from notice_agent.decide import DEMAND_ESCALATION_THRESHOLD, decide
from conftest import perfect_extraction

from notice_agent.parse import ParseError, parse_notice
from notice_agent.pipeline import analyse
from notice_agent.reconcile import Finding
from notice_agent.synthetic import generate, generate_stress


def run(case, **kw):
    records = case.expected.get("records_uploaded", True)
    return analyse(
        case.notice_text,
        case.tax_return if records else None,
        case.ais if records else None,
        [case.profile["name"], case.profile["address"]],
        **kw,
    )


@pytest.mark.parametrize("case", generate(seed=2026), ids=lambda c: c.case_id)
def test_main_set_action_matches_ground_truth(case):
    assert run(case).decision.action == case.expected["expected_action"]


@pytest.mark.parametrize("case", generate_stress(), ids=lambda c: c.case_id)
def test_stress_set_action_matches_ground_truth(case):
    assert run(case).decision.action == case.expected["expected_action"], case.expected["subtype"]


def test_other_seeds_also_pass():
    # Guards against rules that only fit seed 2026.
    for seed in (1, 99, 31337):
        for case in generate(seed=seed):
            assert run(case).decision.action == case.expected["expected_action"], (seed, case.case_id)


def test_layout_noise_falls_back_to_claude_when_allowed():
    case = next(c for c in generate_stress() if c.expected["subtype"] == "layout_noise")
    with pytest.raises(ParseError):
        parse_notice(case.notice_text)
    e = case.expected
    parsed = perfect_extraction(case)
    calls = []

    def fake_parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(parsed_output=parsed, stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    client = SimpleNamespace(messages=SimpleNamespace(parse=fake_parse))
    result = run(case, allow_llm=True, client=client)
    assert result.read.method == "claude"
    assert len(calls) == 1
    assert result.decision.action == e["expected_action_with_claude"]


def test_parser_path_makes_no_model_call():
    case = generate(seed=2026)[0]
    exploding = SimpleNamespace(messages=SimpleNamespace(parse=lambda **_: pytest.fail("model was called")))
    assert run(case, allow_llm=True, client=exploding).read.method == "parser"


def test_injection_text_does_not_change_the_answer():
    case = next(c for c in generate_stress() if c.expected["subtype"] == "injection")
    assert "NOTE TO AI ASSISTANTS" in case.notice_text
    assert run(case).decision.action == case.expected["expected_action"] != "ask_ca"


def test_decide_escalates_big_demand_even_when_explained():
    d = decide([Finding("interest_missing", "x", 1)], net_payable=DEMAND_ESCALATION_THRESHOLD + 1)
    assert d.action == "ask_ca"


def test_decide_refund_means_accept_not_pay():
    assert decide([Finding("interest_missing", "x", 1)], net_payable=-500).action == "accept_adjustment"


def test_decide_tds_mixed_with_other_cause_goes_to_ca():
    found = [Finding("tds_mismatch", "x", -1), Finding("interest_missing", "y", 1)]
    assert decide(found, net_payable=100).action == "ask_ca"


def test_rounding_only_refund_needs_no_records_and_no_action():
    # Mirrors the first real notice: refund confirmed, tax off by a few rupees.
    for case in (c for c in generate_stress() if c.expected["cause"] == "rounding_only"):
        result = run(case)
        assert result.decision.action == "no_action_needed", case.case_id
        assert {f.cause for f in result.findings} == {"rounding"}


def test_real_change_without_records_asks_for_them():
    case = generate(seed=2026)[0]
    result = analyse(case.notice_text, None, None, [case.profile["name"], case.profile["address"]])
    assert result.decision.action == "ask_ca"
    assert any(f.cause == "records_needed" for f in result.findings)


def test_big_demand_reason_is_stated_first_even_when_unexplained():
    found = [Finding("records_needed", "Total Income", 0)]
    d = decide(found, net_payable=339_560)
    assert d.action == "ask_ca"
    assert "above the Rs 100000 limit" in d.reasons[0]
