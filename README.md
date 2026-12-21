# tax-notice-agent

Reads an Indian income-tax intimation under section 143(1), explains it in plain
language, checks every number in code against the taxpayer's own records, and
drafts a response that a human approves. Not tax advice: it says "ask a CA" when
it should not decide.

Status: Day 1 of 13. Data models and the PII masker are done and tested.

## Run the tests

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

## Design so far

- `models.py`: `NoticeFacts` and `NoticeLine`. Money is whole rupees as `int`.
- `masking.py`: replaces PAN, Aadhaar (Verhoeff-checked), bank accounts (only after
  an account keyword), mobiles, emails and caller-supplied names with tokens before
  any text reaches a model.

Known gaps: addresses are masked only when passed in as known values; a 10-digit
amount written without commas would be masked as a mobile number.
