"""Step 6: the web page. Upload a notice, read the explanation, edit and approve the draft.

Run:  uvicorn notice_agent.web.app:app --reload
Then open http://127.0.0.1:8000

Claude is off unless NOTICE_AGENT_ALLOW_LLM=1 is set (and a key is in .env), so
the page costs nothing to run. Analyses are kept in memory only and vanish when
the server stops; the audit log stores fingerprints, never the notice itself.
"""

from __future__ import annotations

import io
import json
import os
import uuid
from dataclasses import dataclass
from html import escape
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse, Response

from ..audit import AuditLog
from ..masking import mask, unmask
from ..models import AIS, TaxReturn
from ..pipeline import Analysis, analyse
from ..respond import _CAUSE_TEXT, ACTION_TITLES, deadline, deadline_ics, draft, explain, rupees

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
AUDIT = AuditLog(Path(os.environ.get("NOTICE_AGENT_AUDIT_LOG", ROOT / "audit" / "audit.jsonl")))
ALLOW_LLM = os.environ.get("NOTICE_AGENT_ALLOW_LLM") == "1"
MAX_UPLOAD = 2_000_000  # bytes

app = FastAPI(title="Tax notice agent")


@dataclass
class Case:
    analysis: Analysis
    draft: str
    approved_draft: str | None = None


CASES: dict[str, Case] = {}

STYLE = """
body{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1f2328;line-height:1.5}
h1{font-size:1.6rem}h2{font-size:1.15rem;margin-top:2rem}
textarea{width:100%;font-family:ui-monospace,monospace;font-size:.85rem}
.box{border:1px solid #d0d7de;border-radius:8px;padding:1rem;margin:1rem 0}
.action{margin:.5rem 0;font-size:1.2rem;font-weight:600;padding:.8rem 1rem;border-radius:8px}
.ok{background:#dafbe1}.pay{background:#fff8c5}.ca{background:#ffebe9}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #d0d7de;padding:.35rem;text-align:left;vertical-align:top}
button{font-size:1rem;padding:.5rem 1rem;margin-right:.5rem;cursor:pointer}
.muted{color:#656d76;font-size:.9rem}
"""


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title)}</title><style>{STYLE}</style></head><body>{body}"
        f"<p class='muted'><a href='/'>New notice</a> · <a href='/audit'>Audit log</a></p></body></html>"
    )


def _samples() -> list[tuple[str, str, str]]:
    out = []
    for set_name in ("synthetic", "stress"):
        index = DATA / set_name / "index.csv"
        if not index.exists():
            continue
        rows = index.read_text().splitlines()[1:]
        seen = set()
        for row in rows:
            case_id, *rest = row.split(",")
            label = rest[1] if len(rest) > 1 else ""
            if label not in seen:  # one example of each kind
                seen.add(label)
                out.append((set_name, case_id, label))
    return out


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    samples = "".join(
        f"<li><a href='/sample/{s}/{c}'>{escape(c)}</a> <span class='muted'>{escape(s)}: {escape(label)}</span></li>"
        for s, c, label in _samples()
    )
    claude = "on (may cost money)" if ALLOW_LLM else "off: plain-code reader only, no API calls"
    body = f"""
<h1>Understand an income-tax 143(1) notice</h1>
<p>Paste the text of your intimation or upload it. Add your filed return and AIS (as JSON) so the agent can check
the department's changes against your own records. Nothing is sent anywhere: Claude is <b>{claude}</b>.</p>
<form class='box' method='post' action='/analyse' enctype='multipart/form-data'>
<p><b>Notice</b> (paste text, or upload a .txt or text-based .pdf)</p>
<textarea name='notice_text' rows='10' placeholder='Intimation u/s 143(1) ...'></textarea>
<p><input type='file' name='notice_file' accept='.txt,.pdf'></p>
<p><b>Your records</b> (optional) return JSON <input type='file' name='itr_file' accept='.json'>
AIS JSON <input type='file' name='ais_file' accept='.json'></p>
<p><b>Extra things to hide</b> (optional, one per line: your name, address, employer)</p>
<textarea name='known_values' rows='3'></textarea>
<p><button type='submit'>Explain this notice</button></p>
</form>
<h2>Or try a synthetic example</h2><ul>{samples}</ul>
<p class='muted'>Synthetic examples are generated, not real people. This tool gives information, not tax advice.</p>
"""
    return page("Tax notice agent", body)


async def _read_upload(f: UploadFile | None) -> bytes | None:
    if f is None or not f.filename:
        return None
    data = await f.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (2 MB limit)")
    return data


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    except Exception as exc:  # malformed or encrypted PDFs
        raise HTTPException(400, f"Could not read that PDF: {exc}") from exc


def _run(notice: str, itr: TaxReturn | None, ais: AIS | None, known: list[str]) -> str:
    if not notice.strip():
        raise HTTPException(400, "The notice is empty. Scanned PDFs have no text; paste the text instead.")
    a = analyse(notice, itr, ais, known_values=known, allow_llm=ALLOW_LLM)
    masked, mapping = mask(notice, known_values=known)
    case_id = uuid.uuid4().hex[:12]
    # The draft is written from masked facts, then personal details are put back for the person only.
    CASES[case_id] = Case(a, unmask(draft(a), mapping))
    AUDIT.analysed(case_id, masked, a)
    return case_id


@app.post("/analyse", response_class=HTMLResponse)
async def analyse_upload(
    notice_text: str = Form(""),
    known_values: str = Form(""),
    notice_file: UploadFile | None = File(None),
    itr_file: UploadFile | None = File(None),
    ais_file: UploadFile | None = File(None),
) -> HTMLResponse:
    raw = await _read_upload(notice_file)
    if raw is not None:
        notice_text = _pdf_text(raw) if raw[:4] == b"%PDF" else raw.decode("utf-8", errors="replace")
    try:
        itr_raw, ais_raw = await _read_upload(itr_file), await _read_upload(ais_file)
        itr = TaxReturn.model_validate_json(itr_raw) if itr_raw else None
        ais = AIS.model_validate_json(ais_raw) if ais_raw else None
    except ValueError as exc:
        raise HTTPException(400, f"Could not read the return or AIS JSON: {exc}") from exc
    known = [v.strip() for v in known_values.splitlines() if v.strip()]
    return result(_run(notice_text, itr, ais, known))


@app.get("/sample/{set_name}/{case}", response_class=HTMLResponse)
def sample(set_name: str, case: str) -> HTMLResponse:
    if set_name not in ("synthetic", "stress") or not case.replace("_", "").isalnum():
        raise HTTPException(404)
    folder = DATA / set_name / case
    if not folder.is_dir():
        raise HTTPException(404, "No such example; run scripts/generate_cases.py first")
    profile = json.loads((folder / "profile.json").read_text())
    expected = json.loads((folder / "expected.json").read_text())
    with_records = expected.get("records_uploaded", True)
    itr = TaxReturn.model_validate_json((folder / "itr.json").read_text()) if with_records else None
    ais = AIS.model_validate_json((folder / "ais.json").read_text()) if with_records else None
    known = [profile[k] for k in ("name", "address", "employer") if profile.get(k)]
    return result(_run((folder / "notice.txt").read_text(), itr, ais, known))


@app.get("/case/{case_id}", response_class=HTMLResponse)
def result(case_id: str) -> HTMLResponse:
    case = CASES.get(case_id)
    if case is None:
        raise HTTPException(404, "Unknown or expired case (cases are kept in memory only)")
    a = case.analysis
    action = a.decision.action
    tone = "ok" if action in ("no_action_needed", "accept_adjustment") else "ca" if action == "ask_ca" else "pay"
    bullets = "".join(f"<li>{escape(x)}</li>" for x in explain(a) if not x.startswith("Warning: "))
    warn = "".join(f"<div class='action ca'>{escape(w)}</div>" for w in a.warnings)
    findings = "".join(
        f"<tr><td>{escape(_CAUSE_TEXT[f.cause])}</td><td>{escape(f.item)}</td><td>{escape(rupees(f.amount))}</td>"
        f"<td>{escape('; '.join(f.evidence))}</td></tr>"
        for f in a.findings
    ) or "<tr><td colspan='4'>None</td></tr>"
    reader = a.read.method if a.read else "did not read"
    body = f"""
<h1>What your notice says</h1>
{warn}<div class='action {tone}'>Recommended: {escape(ACTION_TITLES[action])}</div>
<ul>{bullets}</ul>
<h2>Checks against your records</h2>
<table><tr><th>Finding</th><th>Row</th><th>Amount</th><th>Evidence</th></tr>{findings}</table>
<p class='muted'>Read by: {escape(reader)}. The action comes from a fixed rule table in code, not from the model.</p>
<h2>Draft (edit it, then approve)</h2>
<form method='post' action='/case/{case_id}/decide'>
<textarea name='response_text' rows='16'>{escape(case.draft)}</textarea>
<p><button name='choice' value='approve'>Approve</button><button name='choice' value='reject'>Reject</button></p>
</form>
<p class='muted'>Approving only saves your approved text and a calendar reminder for you to use. Nothing is filed or sent.</p>
"""
    return page("Your notice", body)


@app.post("/case/{case_id}/decide", response_class=HTMLResponse)
def decide_case(case_id: str, choice: str = Form(...), response_text: str = Form("")) -> HTMLResponse:
    case = CASES.get(case_id)
    if case is None:
        raise HTTPException(404, "Unknown or expired case")
    if choice not in ("approve", "reject"):
        raise HTTPException(400, "choice must be approve or reject")
    text = response_text.replace("\r\n", "\n")
    approved = choice == "approve"
    AUDIT.decided(case_id, approved, text, edited=text.strip() != case.draft.strip())
    if not approved:
        case.approved_draft = None
        return page("Rejected", "<h1>Rejected</h1><p>Nothing was saved except an audit entry. You can start again.</p>")
    case.approved_draft = text
    d = deadline(case.analysis)
    links = f"<li><a href='/case/{case_id}/draft.txt'>Download the approved text</a></li>"
    if d:
        links += f"<li><a href='/case/{case_id}/deadline.ics'>Add the deadline ({d:%d %b %Y}) to your calendar</a></li>"
    return page("Approved", f"<h1>Approved</h1><ul>{links}</ul><p>Now copy the text where the draft says (portal, email or your CA).</p>")


@app.get("/case/{case_id}/draft.txt", response_class=PlainTextResponse)
def download_draft(case_id: str) -> PlainTextResponse:
    case = CASES.get(case_id)
    if case is None or case.approved_draft is None:
        raise HTTPException(404, "Approve the draft first")
    return PlainTextResponse(case.approved_draft, headers={"Content-Disposition": "attachment; filename=notice-response.txt"})


@app.get("/case/{case_id}/deadline.ics")
def download_ics(case_id: str) -> Response:
    case = CASES.get(case_id)
    if case is None or case.approved_draft is None:
        raise HTTPException(404, "Approve the draft first")
    ics = deadline_ics(case.analysis)
    if ics is None:
        raise HTTPException(404, "No deadline for this notice")
    return Response(ics, media_type="text/calendar", headers={"Content-Disposition": "attachment; filename=notice-deadline.ics"})


@app.get("/audit", response_class=HTMLResponse)
def audit() -> HTMLResponse:
    rows = "".join(
        "<tr>" + "".join(f"<td>{escape(str(e.get(k, '')))}</td>" for k in ("at", "event", "case", "action", "causes", "edited_by_person")) + "</tr>"
        for e in reversed(AUDIT.entries()[-200:])
    )
    return page("Audit log", f"<h1>Audit log</h1><p class='muted'>Fingerprints only; no notice text is stored.</p>"
                f"<table><tr><th>When (UTC)</th><th>Event</th><th>Case</th><th>Action</th><th>Causes</th><th>Edited</th></tr>{rows}</table>")
