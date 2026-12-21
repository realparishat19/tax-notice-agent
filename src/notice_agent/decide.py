"""Step 5: turn findings into one recommended action. A fixed rule table, in code.

The model never chooses the action. That keeps the decision auditable, testable,
and immune to instructions hidden inside a document.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .reconcile import UNRESOLVED, Finding

Action = Literal["no_action_needed", "agree_and_pay", "accept_adjustment", "disagree_tds_contact_deductor", "ask_ca"]

# Agreed with Parisha on 2026-12-21: above this demand, a person should see a CA.
DEMAND_ESCALATION_THRESHOLD = 100_000


@dataclass
class Decision:
    action: Action
    reasons: list[str]
    net_payable: int


def decide(findings: list[Finding], net_payable: int, taxpayer_net: int | None = None) -> Decision:
    causes = {f.cause for f in findings} - {"rounding"}
    if not causes:
        # Nothing but rounding: the department agrees with the return.
        if net_payable <= 0:
            what = f"refund of {-net_payable} confirmed" if net_payable < 0 else "no refund and no demand"
            return Decision("no_action_needed", [f"Return accepted as filed ({what}); differences are only rounding"], net_payable)
        return Decision("agree_and_pay", [f"Return accepted as filed; the {net_payable} you declared is still unpaid"], net_payable)
    big = net_payable > DEMAND_ESCALATION_THRESHOLD
    big_reason = f"Demand of Rs {net_payable} is above the Rs {DEMAND_ESCALATION_THRESHOLD} limit for this tool: please see a CA"
    if causes & UNRESOLVED:
        reasons = [big_reason] if big else []
        reasons.append(f"Could not explain: {', '.join(sorted(causes & UNRESOLVED))}")
        return Decision("ask_ca", reasons, net_payable)
    if big:
        return Decision("ask_ca", [big_reason], net_payable)
    if "tds_mismatch" in causes:
        if len(causes) > 1:
            return Decision("ask_ca", ["TDS mismatch combined with other changes"], net_payable)
        return Decision("disagree_tds_contact_deductor", ["Deductor reported less TDS than the return claims"], net_payable)
    action: Action = "agree_and_pay" if net_payable > 0 else "accept_adjustment"
    return Decision(action, [f"Explained by: {', '.join(sorted(causes))}"], net_payable)

