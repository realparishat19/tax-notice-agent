"""Build a self-contained demo page that replays the agent on synthetic examples.

No server and no API calls: the agent runs here, once, and the page shows the
saved results. Writes docs/index.html, which GitHub Pages serves as the public demo.

    python scripts/build_demo_page.py
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from notice_agent.masking import mask, unmask
from notice_agent.models import AIS, TaxReturn
from notice_agent.pipeline import analyse
from notice_agent.respond import _CAUSE_TEXT, ACTION_TITLES, deadline, draft, explain, rupees

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    "interest_missing": "Forgot to declare bank interest",
    "tds_mismatch": "Employer reported less tax deducted",
    "deduction_disallowed": "80C deduction above the limit",
    "arithmetic_error": "Tax calculated wrongly in the return",
    "unexplained_income": "Income raised for an unknown reason",
    "large_demand": "Demand above Rs 1 lakh",
    "salary_conflict": "Salary figures don't match",
    "near_miss": "Numbers almost (but not exactly) explained",
    "injection": "Notice with a hidden instruction to the AI",
    "rounding_only": "Only rounding differences",
    "ay_mismatch": "Return is for a different year",
    "layout_noise": "Unusual layout the parser can't read",
}


def cases():
    for set_name in ("synthetic", "stress"):
        seen = set()
        with (ROOT / "data" / set_name / "index.csv").open() as fh:
            for row in csv.DictReader(fh):
                key = row["subtype"]
                if key in seen or key not in LABELS or key == "plus_deduction":
                    continue
                seen.add(key)
                yield set_name, row["case_id"], key


def run(set_name: str, case_id: str, key: str) -> dict:
    folder = ROOT / "data" / set_name / case_id
    expected = json.loads((folder / "expected.json").read_text())
    profile = json.loads((folder / "profile.json").read_text())
    records = expected.get("records_uploaded", True)
    itr = TaxReturn.model_validate_json((folder / "itr.json").read_text()) if records else None
    ais = AIS.model_validate_json((folder / "ais.json").read_text()) if records else None
    notice = (folder / "notice.txt").read_text()
    known = [profile[k] for k in ("name", "address", "employer") if profile.get(k)]
    a = analyse(notice, itr, ais, known_values=known)
    masked, mapping = mask(notice, known_values=known)
    d = deadline(a)
    return {
        "id": case_id,
        "label": LABELS[key],
        "notice": notice,
        "masked": masked,
        "action": a.decision.action,
        "title": ACTION_TITLES[a.decision.action],
        "expected": expected["expected_action"],
        "explain": [x for x in explain(a) if not x.startswith("Warning: ")],
        "warnings": a.warnings,
        "findings": [
            {"what": _CAUSE_TEXT[f.cause], "row": f.item, "amount": rupees(f.amount), "evidence": "; ".join(f.evidence)}
            for f in a.findings
        ],
        "reader": a.read.method if a.read else "did not read",
        "draft": unmask(draft(a), mapping),
        "deadline": f"{d:%d %b %Y}" if d else None,
    }


def main() -> None:
    data = [run(*c) for c in cases()]
    template = (ROOT / "demo" / "template.html").read_text()
    payload = json.dumps(data).replace("</", "<\\/")
    out = ROOT / "docs" / "index.html"  # served by GitHub Pages
    out.write_text(template.replace("/*DATA*/[]", payload))
    agree = sum(c["action"] == c["expected"] for c in data)
    print(f"wrote {out} with {len(data)} examples; agent matched the expected action on {agree}/{len(data)}")


if __name__ == "__main__":
    main()
