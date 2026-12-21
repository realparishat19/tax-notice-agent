"""Free end-to-end eval: run the agent (parser path, no Claude) on every synthetic case.

    python scripts/eval_pipeline.py

Scores the recommended action against the generator's ground truth and writes
results/pipeline_<timestamp>.json. Costs nothing.
"""

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from notice_agent.models import AIS, TaxReturn
from notice_agent.pipeline import analyse

parser = argparse.ArgumentParser()
parser.add_argument("--data", type=Path, default=Path("data/synthetic"))
args = parser.parse_args()
data = args.data
def _cause_ok(expected: dict, found: set[str]) -> bool | None:
    """For cases with a real cause, did we find exactly that cause (and nothing else)?"""
    if expected["cause"] in ("ask_ca", "rounding_only"):
        return None
    want = set(expected["subtype"].split("+")) if "+" in expected["subtype"] else {expected["cause"]}
    return found == want if found else None


rows = []
for d in sorted(p for p in data.iterdir() if p.is_dir()):
    expected = json.loads((d / "expected.json").read_text())
    profile = json.loads((d / "profile.json").read_text())
    with_records = expected.get("records_uploaded", True)
    result = analyse(
        (d / "notice.txt").read_text(),
        TaxReturn.model_validate_json((d / "itr.json").read_text()) if with_records else None,
        AIS.model_validate_json((d / "ais.json").read_text()) if with_records else None,
        known_values=[profile["name"], profile["address"]],
    )
    rows.append(
        {
            "case_id": d.name,
            "expected_cause": expected["cause"],
            "subtype": expected["subtype"],
            "expected_action": expected["expected_action"],
            "predicted_action": result.decision.action,
            "correct": result.decision.action == expected["expected_action"],
            "cause_correct": _cause_ok(expected, {f.cause for f in result.findings} - {"rounding"}),
            "found_causes": sorted({f.cause for f in result.findings} - {"rounding"}),
            "reasons": result.decision.reasons,
            "read_method": result.read.method if result.read else None,
        }
    )

def _ratio(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 4) if flags else None


total = len(rows)
correct = sum(r["correct"] for r in rows)
should_escalate = [r for r in rows if r["expected_action"] == "ask_ca"]
did_escalate = [r for r in rows if r["predicted_action"] == "ask_ca"]
summary = {
    "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "reader": "parser only (no Claude calls, $0)",
    "cases": total,
    "action_accuracy": round(correct / total, 4),
    "ask_ca_recall": round(sum(r["correct"] for r in should_escalate) / len(should_escalate), 4),
    "ask_ca_precision": round(sum(r["expected_action"] == "ask_ca" for r in did_escalate) / len(did_escalate), 4) if did_escalate else None,
    "cause_accuracy": _ratio([r["cause_correct"] for r in rows if r["cause_correct"] is not None]),
    "by_subtype": {
        sub: f"{sum(r['correct'] for r in rows if r['subtype'] == sub)}/{n}"
        for sub, n in Counter(r["subtype"] for r in rows).items()
    },
    "wrong_cases": [r["case_id"] for r in rows if not r["correct"]],
}
out = Path("results") / f"pipeline_{data.name}_{summary['run_at'][:19].replace(':', '')}.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")
print(json.dumps(summary, indent=2))
