"""Typed data the rest of the pipeline relies on.

Amounts are whole rupees stored as int. Floats can't represent money exactly
(0.1 + 0.2 != 0.3), and tax notices round to the rupee anyway.
"""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, computed_field, field_validator

_AY_PATTERN = re.compile(r"^(\d{4})-(\d{2})$")


class NoticeLine(BaseModel):
    """One row of the notice: the taxpayer's figure next to the department's."""

    item: str = Field(min_length=1, description="Label as printed, e.g. 'Income from other sources'")
    taxpayer_amount: int = Field(description="Figure from the return as filed, in rupees")
    department_amount: int = Field(description="Figure as computed under section 143(1), in rupees")

    @computed_field
    @property
    def difference(self) -> int:
        """Department minus taxpayer. Positive means the department says more."""
        return self.department_amount - self.taxpayer_amount


class NoticeFacts(BaseModel):
    """Everything we extract from one intimation before any decision is made."""

    assessment_year: str = Field(description="Format '2025-26'")
    notice_date: date
    din: str = Field(min_length=1, description="Document Identification Number printed on the notice")
    lines: list[NoticeLine] = Field(default_factory=list)

    @field_validator("assessment_year")
    @classmethod
    def _check_assessment_year(cls, value: str) -> str:
        match = _AY_PATTERN.match(value.strip())
        if not match:
            raise ValueError(f"assessment year must look like '2025-26', got {value!r}")
        start, end = int(match.group(1)), int(match.group(2))
        if (start + 1) % 100 != end:
            raise ValueError(f"assessment year {value!r} must span two consecutive years")
        return value.strip()

    @property
    def mismatched_lines(self) -> list[NoticeLine]:
        """Only the rows where the department disagrees with the return."""
        return [line for line in self.lines if line.difference != 0]
