from conftest import perfect_extraction  # noqa: F401  (keeps conftest import style)

import json
from pathlib import Path

import pytest

from notice_agent.models import AIS, TaxReturn
from notice_agent.pipeline import analyse
from notice_agent.respond import deadline, deadline_ics, draft, explain, rupees

DATA = Path(__file__).resolve().parents[1] / "data"


def _case(set_name, case_id, records=True):
    folder = DATA / set_name / case_id
    itr = TaxReturn.model_validate_json((folder / "itr.json").read_text()) if records else None
    ais = AIS.model_validate_json((folder / "ais.json").read_text()) if records else None
    return analyse((folder / "notice.txt").read_text(), itr, ais), json.loads((folder / "expected.json").read_text())


def test_rupees_uses_indian_grouping():
    assert rupees(1234567) == "Rs 12,34,567"
    assert rupees(-16220) == "Rs 16,220"
    assert rupees(999) == "Rs 999"


def test_every_main_case_gets_an_explanation_and_a_draft():
    for folder in sorted((DATA / "synthetic").iterdir()):
        if not folder.is_dir():
            continue
        a, expected = _case("synthetic", folder.name)
        assert a.decision.action == expected["expected_action"]
        assert explain(a) and draft(a)


@pytest.mark.parametrize("action,needle", [
    ("agree_and_pay", "Demand is correct"),
    ("disagree_tds_contact_deductor", "Form 24Q"),
    ("accept_adjustment", "accept it"),
    ("ask_ca", "Brief for my CA"),
])
def test_draft_matches_action(action, needle):
    for folder in sorted((DATA / "synthetic").iterdir()):
        if folder.is_dir() and json.loads((folder / "expected.json").read_text())["expected_action"] == action:
            a, _ = _case("synthetic", folder.name)
            assert needle in draft(a)
            return
    pytest.skip(f"no {action} case")


def test_deadline_is_30_days_and_ics_is_valid():
    a, expected = _case("synthetic", "case_001")
    d = deadline(a)
    assert (d - a.read.facts.notice_date).days == 30
    ics = deadline_ics(a)
    assert ics.startswith("BEGIN:VCALENDAR") and f"DTSTART;VALUE=DATE:{d:%Y%m%d}" in ics and "\r\n" in ics


def test_draft_never_contains_the_pan():
    a, _ = _case("synthetic", "case_001")
    pan = json.loads((DATA / "synthetic" / "case_001" / "profile.json").read_text())["pan"]
    assert pan not in draft(a)


def test_unsupported_notice_gets_a_ca_brief_without_figures():
    a = analyse("NOTICE UNDER SECTION 143(2) OF THE INCOME-TAX ACT\nscrutiny")
    assert a.decision.action == "ask_ca"
    assert "Brief for my CA" in draft(a) and deadline_ics(a) is None
