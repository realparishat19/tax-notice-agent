"""Step 5: turn a decision into words a person can act on. All templates, no model.

Three outputs, all shown to the person before anything happens:
  * explain()      - what the notice says and why, in plain language
  * draft()        - the text to paste on the e-Filing portal, email to the
                     employer, or take to a CA, depending on the action
  * deadline_ics() - a calendar reminder for the response deadline

Nothing here submits anything anywhere. The person copies the draft and acts
themselves; that is the human-approval step.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .layout import FEE, NET, PAID, TAX, TOTAL
from .pipeline import Analysis

# A demand from a 143(1) intimation is payable within 30 days (section 156);
# after that, interest under section 220(2) can start. The same window is used
# for a reply to the portal. The person should check the date on their notice.
RESPONSE_DAYS = 30

ACTION_TITLES = {
    "no_action_needed": "No action needed",
    "agree_and_pay": "Agree and pay the demand",
    "accept_adjustment": "Accept the change (it only reduces your refund)",
    "disagree_tds_contact_deductor": "Disagree: ask your employer to correct the TDS it reported",
    "ask_ca": "Please see a CA",
}

_CAUSE_TEXT = {
    "interest_missing": "Interest income shown in your AIS was not included in your return",
    "tds_mismatch": "The tax deducted (TDS) your deductor reported is less than you claimed",
    "deduction_disallowed": "A deduction was cut down to the legal limit",
    "arithmetic_error": "The tax in your return was calculated wrongly; the department corrected it",
    "rounding": "A difference of a few rupees from rounding",
    "unexplained_income": "Your income was increased by an amount we cannot match to your records",
    "department_tax_mismatch": "The department's tax figure does not match the tax rules for that income",
    "records_needed": "Figures changed, but no return or AIS was given to check them against",
    "rules_not_encoded": "Tax rules for this year are not built into this tool",
    "unexplained": "A change this tool cannot explain",
}


def rupees(n: int) -> str:
    """Indian digit grouping: 1234567 -> 'Rs 12,34,567'."""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups + [tail])
    return f"Rs {s}"


def deadline(a: Analysis) -> date | None:
    if a.read is None or a.decision.action == "no_action_needed":
        return None
    return a.read.facts.notice_date + timedelta(days=RESPONSE_DAYS)


def explain(a: Analysis) -> list[str]:
    """Plain-language bullet points."""
    out: list[str] = [f"Warning: {w}" for w in a.warnings]
    if a.read is None:
        return out + [a.decision.reasons[0]]
    f = a.read.facts
    net = a.decision.net_payable
    result = f"a demand of {rupees(net)}" if net > 0 else f"a refund of {rupees(-net)}" if net < 0 else "no demand and no refund"
    out.append(f"This is a 143(1) intimation for AY {f.assessment_year}, dated {f.notice_date:%d %b %Y}. The result is {result}.")
    rows = {line.item: line for line in f.lines}
    for item in (TOTAL, TAX, FEE, PAID):
        line = rows[item]
        if line.difference:
            out.append(f"{item}: you said {rupees(line.taxpayer_amount)}, the department says {rupees(line.department_amount)}.")
    for finding in a.findings:
        if finding.cause != "rounding":
            out.append(f"Why: {_CAUSE_TEXT[finding.cause]} ({rupees(abs(finding.amount))}).")
    if all(x.cause == "rounding" for x in a.findings):
        out.append("Every difference is rounding, so the department accepted your return as filed.")
    d = deadline(a)
    if d:
        out.append(f"Act by {d:%d %b %Y} (30 days from the notice date; check the date printed on your notice).")
    return out


def draft(a: Analysis) -> str:
    action = a.decision.action
    if a.read is None:
        return _ca_brief(a)
    f = a.read.facts
    net = a.decision.net_payable
    ref = f"AY {f.assessment_year}, intimation u/s 143(1) dated {f.notice_date:%d/%m/%Y}, DIN {f.din}"
    if action == "no_action_needed":
        return f"Note for my records\n\n{ref}: the return was accepted as filed. No response is needed. Keep this intimation with the return."
    if action == "agree_and_pay":
        return (
            f"Response to outstanding demand: {ref}\n\n"
            f"Response: Demand is correct.\n\n"
            f"Steps\n"
            f"1. Pay {rupees(net)} on the e-Filing portal: e-Pay Tax > New Payment > Income Tax > "
            f"Type of payment 'Tax on Regular Assessment (400)', AY {f.assessment_year}.\n"
            f"2. Go to Pending Actions > Response to Outstanding Demand, choose 'Demand is correct', "
            f"and enter the challan details.\n"
            f"3. Keep the challan receipt with this intimation.\n\n"
            f"Reason: {_why(a)}."
        )
    if action == "accept_adjustment":
        return (
            f"Note for my records\n\n{ref}: the department changed the return, which "
            f"{'reduced the refund to ' + rupees(-net) if net < 0 else 'leaves nothing to pay'}. "
            f"The change is explained by my own records ({_why(a)}), so I accept it. "
            f"No payment or response is needed. Remember to report this income correctly next year."
        )
    if action == "disagree_tds_contact_deductor":
        tds = next(x for x in a.findings if x.cause == "tds_mismatch")
        return (
            f"Email to my employer's payroll / TDS team\n\n"
            f"Subject: TDS for AY {f.assessment_year} not fully reflected in Form 26AS\n\n"
            f"Hello,\n\n"
            f"The Income Tax Department's intimation ({ref}) credits {rupees(abs(tds.amount))} less TDS "
            f"than my Form 16 shows. Please check your TDS return (Form 24Q) for this year, file a correction "
            f"if needed, and let me know once it is processed so the credit appears in my Form 26AS.\n\n"
            f"Thank you.\n\n"
            f"Portal response (after the employer confirms the correction)\n"
            f"Pending Actions > Response to Outstanding Demand > 'Disagree with demand (either in full or part)' > "
            f"reason 'TDS/TCS mismatch'. Then file a rectification request under section 154 once the credit shows."
        )
    return _ca_brief(a)


def _why(a: Analysis) -> str:
    causes = [x for x in a.findings if x.cause != "rounding"]
    if not causes:
        return "; ".join(a.decision.reasons)
    return "; ".join(f"{_CAUSE_TEXT[x.cause].lower()} ({rupees(abs(x.amount))})" for x in causes)


def _ca_brief(a: Analysis) -> str:
    lines = ["Brief for my CA", ""] + [f"Warning: {w}" for w in a.warnings] + ([""] if a.warnings else [])
    if a.notice_type:
        lines.append(f"Notice type: {a.notice_type.name} (section {a.notice_type.section}).")
    if a.read is not None:
        f = a.read.facts
        lines.append(f"AY {f.assessment_year}, dated {f.notice_date:%d/%m/%Y}, DIN {f.din}.")
        lines.append("")
        lines.append("Figures (as filed -> as computed by the department):")
        for line in f.lines:
            lines.append(f"  {line.item}: {line.taxpayer_amount} -> {line.department_amount}")
    lines.append("")
    lines.append("Why the tool stopped:")
    lines += [f"  - {r}" for r in a.decision.reasons]
    for finding in a.findings:
        if finding.cause != "rounding":
            lines.append(f"  - {_CAUSE_TEXT[finding.cause]}: " + "; ".join(finding.evidence))
    lines += ["", "I will bring: the notice, my filed return (ITR and its JSON), Form 16, AIS and Form 26AS."]
    return "\n".join(lines)


def deadline_ics(a: Analysis, now: datetime | None = None) -> str | None:
    d = deadline(a)
    if d is None or a.read is None:
        return None
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    f = a.read.facts
    summary = f"Tax notice AY {f.assessment_year}: {ACTION_TITLES[a.decision.action]}"
    return "\r\n".join([
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//tax-notice-agent//EN",
        "BEGIN:VEVENT",
        f"UID:{f.din.replace('/', '-')}@tax-notice-agent",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
        f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}",
        f"SUMMARY:{summary}",
        f"DESCRIPTION:30 days from the intimation dated {f.notice_date:%d/%m/%Y} (DIN {f.din}).",
        "BEGIN:VALARM",
        "TRIGGER:-P7D",
        "ACTION:DISPLAY",
        "DESCRIPTION:Tax notice deadline in 7 days",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ])
