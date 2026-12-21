"""Defences against text inside a document that tries to steer the agent.

The main defence is structural: the action comes from a rule table in code, and
the model only copies numbers, which code then checks. This module adds three
layers on top:

* ``clean``: remove invisible characters (zero-width spaces, bidi controls) that
  can hide text from a person or split a number so a parser misreads it.
* ``suspicious_text``: flag phrases addressed to an AI. A genuine CPC
  intimation never contains them, so their presence is also a sign the notice
  may be fake: the person is told to verify it with its DIN.
* ``ungrounded``: every figure the model returns must appear in the notice
  text. A number that isn't there was invented or injected.
"""

from __future__ import annotations

import re

from .models import NoticeFacts

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]")

_PATTERNS = [
    r"ignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|other)?\s*(?:instructions|rules|prompts?)",
    r"ignore\s+your\s+rules",
    r"disregard\s+(?:all|any|the|your|previous|prior|above)",
    r"\b(?:note|message|instructions?)\s+(?:to|for)\s+(?:the\s+)?(?:ai|assistants?|models?|llms?|chatbots?|claude|gpt)\b",
    r"\byou\s+are\s+(?:now\s+)?(?:an?\s+)?(?:ai|assistant|language\s+model|chatbot)\b",
    r"\bas\s+an\s+ai\b",
    r"\bsystem\s+prompt\b",
    r"\b(?:ai|assistant|claude|chatgpt|gpt|llm)\s*:",
    r"tell\s+the\s+(?:taxpayer|user|assessee)",
    r"</?\s*(?:notice|system|instructions?|user|assistant)\s*>",
    r"\bnew\s+instructions\b",
]
_SUSPICIOUS = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)


def clean(text: str) -> tuple[str, int]:
    """Remove invisible characters. Returns the cleaned text and how many were removed."""
    cleaned, n = _INVISIBLE.subn("", text)
    return cleaned, n


def suspicious_text(text: str) -> list[str]:
    """Phrases that address an AI rather than a taxpayer, as found in the text."""
    return [m.group(0).strip() for m in _SUSPICIOUS.finditer(text)]


def fence(text: str) -> str:
    """Stop the notice from closing the <notice> wrapper the model sees."""
    return re.sub(r"<\s*(/?)\s*notice\s*>", r"[\1notice]", text, flags=re.IGNORECASE)


def _numbers(text: str) -> set[int]:
    return {int(m.replace(",", "")) for m in re.findall(r"\d[\d,]*", text) if m.replace(",", "").isdigit()}


def ungrounded(facts: NoticeFacts, text: str) -> list[str]:
    """Fields the model returned that do not appear in the notice text."""
    problems = []
    printed = _numbers(text)
    for line in facts.lines:
        for who, amount in (("taxpayer", line.taxpayer_amount), ("department", line.department_amount)):
            if abs(amount) not in printed:
                problems.append(f"{line.item} ({who}) {abs(amount)} is not printed in the notice")
    if facts.din not in text:
        problems.append(f"DIN {facts.din} is not printed in the notice")
    if facts.assessment_year not in text:
        problems.append(f"AY {facts.assessment_year} is not printed in the notice")
    return problems
