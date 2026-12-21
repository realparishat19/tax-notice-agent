# tax-notice-agent

Reads an Indian income-tax intimation under section 143(1), explains it in plain
language, checks every number in code against the taxpayer's own records, and
drafts a response that a human approves. Not tax advice: it says "ask a CA" when
it should not decide.

Status: Day 3 of 13. Masking, tax calculator, 50-case synthetic eval set, and Claude-based notice extraction with consistency checks are built and unit-tested. The first live extraction eval has not been run yet.

## Run the tests

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

## Regenerate the eval set

```bash
.venv/bin/python scripts/generate_cases.py --seed 2026
```

Writes `data/synthetic/case_NNN/` with `notice.txt`, `itr.json`, `ais.json`,
`profile.json` and `expected.json` (the known correct cause and action), plus
`index.csv`. All names, PANs and addresses are fake.

| Cause | Cases | Expected action |
| --- | --- | --- |
| Interest income missing from the return | 15 | agree and pay (or accept a smaller refund) |
| TDS claimed but not reported by employer | 10 | disagree, ask employer to fix their TDS return |
| Deduction over the cap, or claimed in the new regime | 10 | agree and pay (or accept a smaller refund) |
| Arithmetic error in the return | 5 | agree and pay |
| Unexplained income, salary conflict, or demand over Rs 1 lakh | 10 | ask a CA |

## Run the extraction eval (costs real API credit)

```bash
cp .env.example .env        # then put your ANTHROPIC_API_KEY in .env
.venv/bin/python scripts/eval_extraction.py --model claude-opus-5-5 --limit 5   # small first
.venv/bin/python scripts/eval_extraction.py --model claude-opus-5-5             # all 50
```

Results land in `results/`. Every number reported below comes from these files.

## Design so far

- `models.py`: `NoticeFacts` and `NoticeLine`. Money is whole rupees as `int`.
- `masking.py`: replaces PAN, Aadhaar (Verhoeff-checked), bank accounts (only after
  an account keyword), mobiles, emails and caller-supplied names with tokens before
  any text reaches a model.

- `tax.py`: tax for AY 2025-26, both regimes, checked against hand-worked figures
  in `tests/test_tax.py` (the generator and the agent share it, so it must be
  checked independently).
- `synthetic.py`: builds each case by creating a specific mismatch, so the right
  answer is exact.

- `extract.py`: Claude reads the masked notice into a typed schema (structured
  outputs). Code then checks the notice's own arithmetic in both columns, so a
  misread digit is rejected instead of trusted. A refusal or truncated answer is
  an error, never a guess.

Simplifications: interest under sections 234A/B/C is zero; resident individuals
under 60; income below Rs 50 lakh; cases avoid the new-regime marginal-relief band.

Known gaps: addresses are masked only when passed in as known values; a 10-digit
amount written without commas would be masked as a mobile number.
