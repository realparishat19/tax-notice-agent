"""Step 5: turn findings into one recommended action. A fixed rule table, in code.

The model never chooses the action. That keeps the decision auditable, testable,
and immune to instructions hidden inside a document.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .reconcile import UNRESOLVED, Finding

Action = Literal["agree_and_pay", "accept_adjustment", "disagree_tds_contact_deductor", "ask_ca"]

# Agreed with Parisha on 2026-12-21: above this demand, a person should see a CA.
DEMAND_ESCALATION_THRESHOLD = 100_000


@dataclass
class Decision:
    action: Action
    reasons: list[str]
    net_payable: int


def decide(findings: list[Finding], net_payable: int) -> Decision:
    causes = {f.cause for f in findings}
    if not findings:
        return Decision("ask_ca", ["The notice shows differences no rule recognises"], net_payable)
    if causes & UNRESOLVED:
        return Decision("ask_ca", [f"Could not explain: {', '.join(sorted(causes & UNRESOLVED))}"], net_payable)
    if net_payable > DEMAND_ESCALATION_THRESHOLD:
        return Decision("ask_ca", [f"Demand of {net_payable} is above the {DEMAND_ESCALATION_THRESHOLD} review threshold"], net_payable)
    if "tds_mismatch" in causes:
        if len(causes) > 1:
            return Decision("ask_ca", ["TDS mismatch combined with other changes"], net_payable)
        return Decision("disagree_tds_contact_deductor", ["Deductor reported less TDS than the return claims"], net_payable)
    action: Action = "agree_and_pay" if net_payable > 0 else "accept_adjustment"
    return Decision(action, [f"Explained by: {', '.join(sorted(causes))}"], net_payable)

