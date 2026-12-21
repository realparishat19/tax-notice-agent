"""Pick the cheapest reliable way to read a notice.

1. Plain-code parser: free. Its output still goes through the same arithmetic checks.
2. Claude: only if the parser can't read the layout and the caller allows it.
"""

from __future__ import annotations

from dataclasses import dataclass

from .extract import ExtractionError, Usage, check_consistency, extract_notice
from .models import NoticeFacts
from .parse import ParseError, parse_notice


@dataclass
class ReadResult:
    facts: NoticeFacts
    method: str  # "parser" or "claude"
    usage: Usage | None = None


def read_notice(masked_text: str, *, allow_llm: bool = False, client=None, model: str | None = None) -> ReadResult:
    try:
        facts = parse_notice(masked_text)
        problems = check_consistency(facts)
        if problems:
            raise ParseError("; ".join(problems))
        return ReadResult(facts=facts, method="parser")
    except ParseError as parse_problem:
        if not allow_llm:
            raise ExtractionError(f"parser could not read the notice ({parse_problem}) and Claude is off") from parse_problem
    kwargs = {"client": client} | ({"model": model} if model else {})
    result = extract_notice(masked_text, **kwargs)
    return ReadResult(facts=result.facts, method="claude", usage=result.usage)
