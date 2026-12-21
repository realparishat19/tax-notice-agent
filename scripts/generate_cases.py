"""Write the synthetic eval set: python scripts/generate_cases.py [--seed 2026] [--out data/synthetic]"""

import argparse
from collections import Counter
from pathlib import Path

from notice_agent.synthetic import generate, generate_stress, write_cases

parser = argparse.ArgumentParser()
parser.add_argument("--seed", type=int, default=2026)
parser.add_argument("--out", type=Path, default=Path("data/synthetic"))
args = parser.parse_args()

cases = generate(args.seed)
write_cases(cases, args.out)
print(f"wrote {len(cases)} cases to {args.out}")
stress = generate_stress()
write_cases(stress, Path("data/stress"))
print(f"wrote {len(stress)} stress cases to data/stress")
for (cause, action), n in sorted(Counter((c.expected["cause"], c.expected["expected_action"]) for c in cases).items()):
    print(f"  {cause:<22} {action:<30} {n}")
