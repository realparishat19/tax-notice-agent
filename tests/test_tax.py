"""Tax values here were worked out by hand, not by the code under test."""

import pytest

from notice_agent.tax import allowed_deductions, compute, round_to_ten


def test_new_regime_12_lakh_salary():
    # 12,00,000 - 75,000 = 11,25,000 taxable
    # 3-7L @5% = 20,000; 7-10L @10% = 30,000; 10-11.25L @15% = 18,750 -> 68,750
    # cess 4% = 2,750 -> 71,500
    c = compute("new", gross_salary=1_200_000, other_income=0, deductions=0)
    assert c.total_income == 1_125_000
    assert c.tax_payable == 71_500


def test_new_regime_rebate_makes_tax_nil_up_to_7_lakh():
    c = compute("new", gross_salary=750_000, other_income=20_000, deductions=0)
    assert c.total_income == 695_000
    assert c.tax_payable == 0


def test_new_regime_marginal_relief_just_above_7_lakh():
    # total income 7,10,000: slab tax 20,000 + 1,000 = 21,000 > excess 10,000 -> tax 10,000 + 4% cess
    c = compute("new", gross_salary=785_000, other_income=0, deductions=0)
    assert c.total_income == 710_000
    assert c.tax_payable == 10_400


def test_old_regime_with_80c():
    # 10,00,000 - 50,000 - 1,50,000 = 8,00,000
    # 2.5-5L @5% = 12,500; 5-8L @20% = 60,000 -> 72,500; cess 2,900 -> 75,400
    c = compute("old", gross_salary=1_000_000, other_income=0, deductions=150_000)
    assert c.tax_payable == 75_400


def test_old_regime_rebate_up_to_5_lakh():
    c = compute("old", gross_salary=530_000, other_income=0, deductions=0)
    assert c.total_income == 480_000
    assert c.tax_payable == 0


def test_new_regime_disallows_chapter_via():
    assert allowed_deductions("new", 150_000, 25_000) == 0


def test_old_regime_caps_80c_and_80d():
    assert allowed_deductions("old", 180_000, 40_000) == 175_000


@pytest.mark.parametrize("raw,expected", [(1234, 1230), (1235, 1240), (1239.9, 1240), (0, 0)])
def test_round_to_ten(raw, expected):
    assert round_to_ten(raw) == expected
