"""Measure how accurately Claude reads the synthetic notices.

    python scripts/eval_extraction.py --limit 5        # Haiku, first sanity check

Needs ANTHROPIC_API_KEY in the environment or in a local .env file (never commit it).
Writes per-case results to results/ and prints a summary. Costs real money:
estimated ~US$0.02 for all 50 on Haiku, ~US$1 on Opus. --max-cost-usd stops the run early.
"""

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from notice_agent.evaluation import score_extraction
from notice_agent.extract import DEFAULT_MODEL, ExtractionError, extract_notice
from notice_agent.masking import mask

parser = argparse.ArgumentParser()
parser.add_argument("--model", default=DEFAULT_MODEL)
parser.add_argument("--limit", type=int, default=50)
parser.add_argument("--data", type=Path, default=Path("data/synthetic"))
parser.add_argument("--max-cost-usd", type=float, default=0.25, help="stop the run once spend passes this")
args = parser.parse_args()

load_dotenv()
client = anthropic.Anthropic()
case_dirs = sorted(p for p in args.data.iterdir() if p.is_dir())[: args.limit]
if not case_dirs:
    sys.exit(f"no cases in {args.data}; run scripts/generate_cases.py first")

rows, field_hits, field_total, spent = [], 0, 0, 0.0
for d in case_dirs:
    if spent >= args.max_cost_usd:
        print(f"stopping: spent ${spent:.4f}, budget ${args.max_cost_usd}")
        break
    expected = json.loads((d / "expected.json").read_text())
    profile = json.loads((d / "profile.json").read_text())
    masked, _ = mask((d / "notice.txt").read_text(), known_values=[profile["name"], profile["address"]])
    row = {"case_id": d.name}
    try:
        result = extract_notice(masked, client=client, model=args.model)
        scores = score_extraction(result.facts, expected)
        row.update(
            status="ok",
            all_correct=all(scores.values()),
            wrong_fields=[k for k, ok in scores.items() if not ok],
            input_tokens=result.usage.input_tokens,
            output_tokens=result.usage.output_tokens,
            latency_s=result.usage.latency_s,
            cost_usd=result.usage.cost_usd,
        )
        spent += result.usage.cost_usd or 0
        field_hits += sum(scores.values())
        field_total += len(scores)
    except ExtractionError as exc:
        row.update(status="rejected", reason=str(exc))
    rows.append(row)
    print(f"{d.name}: {row['status']}{'' if row.get('all_correct', True) else ' WRONG ' + str(row['wrong_fields'])}")

ok = [r for r in rows if r["status"] == "ok"]
summary = {
    "model": args.model,
    "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "cases": len(rows),
    "accepted": len(ok),
    "rejected_by_checks": len(rows) - len(ok),
    "accepted_and_fully_correct": sum(r["all_correct"] for r in ok),
    "accepted_but_wrong": sum(not r["all_correct"] for r in ok),
    "field_accuracy": round(field_hits / field_total, 4) if field_total else None,
    "total_cost_usd": round(sum(r["cost_usd"] or 0 for r in ok), 4),
    "mean_latency_s": round(statistics.mean(r["latency_s"] for r in ok), 2) if ok else None,
    "mean_input_tokens": round(statistics.mean(r["input_tokens"] for r in ok)) if ok else None,
    "mean_output_tokens": round(statistics.mean(r["output_tokens"] for r in ok)) if ok else None,
}
out = Path("results") / f"extraction_{args.model}_{summary['run_at'][:19].replace(':', '')}.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")
print(json.dumps(summary, indent=2))
print(f"saved {out}")
