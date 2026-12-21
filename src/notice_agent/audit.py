"""An append-only audit log: what the agent decided, and what the person approved.

One JSON object per line. It never stores the notice or the draft, only a
SHA-256 fingerprint of each, so the log holds no personal data but can still
prove which document and which text a decision was about.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .pipeline import Analysis


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, record: dict) -> dict:
        record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **record}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return record

    def analysed(self, case_id: str, masked_notice: str, a: Analysis) -> dict:
        return self._write({
            "event": "analysed",
            "case": case_id,
            "notice_sha256": fingerprint(masked_notice),
            "notice_type": a.notice_type.section if a.notice_type else None,
            "reader": a.read.method if a.read else None,
            "action": a.decision.action,
            "causes": sorted({f.cause for f in a.findings}),
            "net_payable": a.decision.net_payable,
            "warnings": len(a.warnings),
        })

    def decided(self, case_id: str, approved: bool, draft_text: str, edited: bool) -> dict:
        return self._write({
            "event": "approved" if approved else "rejected",
            "case": case_id,
            "draft_sha256": fingerprint(draft_text),
            "edited_by_person": edited,
        })

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line]
