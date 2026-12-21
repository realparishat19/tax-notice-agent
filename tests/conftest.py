from notice_agent.extract import ExtractedLine, ExtractedNotice


def perfect_extraction(case) -> ExtractedNotice:
    """What a flawless reader of this case's notice would return (amounts as printed)."""
    e = case.expected
    net = e["net_payable"]
    return ExtractedNotice(
        assessment_year=case.tax_return.assessment_year if e.get("records_uploaded", True) is False else "2025-26",
        notice_date=e["notice_date"],
        din=e["din"],
        banner_kind="demand" if net > 0 else "refund" if net < 0 else "none",
        lines=[
            ExtractedLine(item=line["item"], taxpayer_amount=abs(line["taxpayer_amount"]), department_amount=abs(line["department_amount"]))
            for line in e["lines"]
        ],
    )
