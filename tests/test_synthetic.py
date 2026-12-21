from collections import Counter

import pytest

from notice_agent.masking import mask
from notice_agent.synthetic import DEFAULT_MIX, DEMAND_ESCALATION_THRESHOLD, generate, indian_format


@pytest.fixture(scope="module")
def cases():
    return generate(seed=2026)


def test_mix_matches_the_agreed_split(cases):
    assert Counter(c.expected["cause"] for c in cases) == Counter(DEFAULT_MIX)
    assert len(cases) == 50


def test_same_seed_gives_identical_cases():
    a, b = generate(seed=7), generate(seed=7)
    assert [c.notice_text for c in a] == [c.notice_text for c in b]


def test_every_case_has_a_real_mismatch(cases):
    for c in cases:
        assert c.expected["differing_items"], c.case_id


def test_non_escalated_demands_stay_under_threshold(cases):
    for c in cases:
        if c.expected["cause"] != "ask_ca":
            assert c.expected["demand"] <= DEMAND_ESCALATION_THRESHOLD, c.case_id


def test_large_demand_cases_exceed_threshold(cases):
    big = [c for c in cases if c.expected["subtype"] == "large_demand"]
    assert big
    assert all(c.expected["demand"] > DEMAND_ESCALATION_THRESHOLD for c in big)


def test_actions_follow_the_rules(cases):
    for c in cases:
        e = c.expected
        if e["cause"] == "ask_ca":
            assert e["expected_action"] == "ask_ca"
        elif e["cause"] == "tds_mismatch":
            assert e["expected_action"] == "disagree_tds_contact_deductor"
        else:
            assert e["expected_action"] == ("agree_and_pay" if e["net_payable"] > 0 else "accept_adjustment")


def test_interest_missing_is_explained_by_the_ais(cases):
    for c in cases:
        if c.expected["subtype"] == "interest_missing":
            missing = c.ais.total("savings_interest", "deposit_interest") - c.tax_return.interest_income
            assert missing > 0


def test_unexplained_income_is_not_in_the_ais(cases):
    for c in cases:
        if c.expected["subtype"] == "unexplained_income":
            dept_other = c.expected["lines"][1]["department_amount"]
            assert dept_other > c.ais.total("savings_interest", "deposit_interest")


def test_notice_uses_the_real_cpc_row_labels(cases):
    for printed in ("Total Income", "Tax Liability after relief", "Total Interest And Fee", "Total Taxes Paid", "Intimation u/s 143(1)"):
        assert printed in cases[0].notice_text


def test_every_notice_is_masked_but_keeps_its_din(cases):
    for c in cases:
        masked, _ = mask(c.notice_text, known_values=[c.profile["name"], c.profile["address"]])
        for value in (c.profile["pan"], c.profile["name"], c.profile["address"], c.profile["email"]):
            assert value not in masked, c.case_id
        assert c.expected["din"] in masked, c.case_id


@pytest.mark.parametrize("n,s", [(0, "0"), (999, "999"), (1000, "1,000"), (123456, "1,23,456"), (12345678, "1,23,45,678"), (-8400, "-8,400")])
def test_indian_format(n, s):
    assert indian_format(n) == s
