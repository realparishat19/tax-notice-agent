import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTICE_AGENT_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    import importlib

    import notice_agent.web.app as web

    web = importlib.reload(web)
    return TestClient(web.app), web


def test_home_lists_samples_and_says_claude_is_off(client):
    c, _ = client
    r = c.get("/")
    assert r.status_code == 200 and "case_001" in r.text and "no API calls" in r.text


def test_upload_approve_download_and_audit(client):
    c, web = client
    folder = DATA / "synthetic" / "case_001"
    r = c.post("/analyse", data={"notice_text": "", "known_values": "Rahul Gupta"}, files={
        "notice_file": ("notice.txt", (folder / "notice.txt").read_bytes(), "text/plain"),
        "itr_file": ("itr.json", (folder / "itr.json").read_bytes(), "application/json"),
        "ais_file": ("ais.json", (folder / "ais.json").read_bytes(), "application/json"),
    })
    assert r.status_code == 200 and "Agree and pay" in r.text
    case_id = next(iter(web.CASES))
    # Downloads are locked until the person approves.
    assert c.get(f"/case/{case_id}/draft.txt").status_code == 404
    edited = web.CASES[case_id].draft + "\nPaid from my savings account."
    r = c.post(f"/case/{case_id}/decide", data={"choice": "approve", "response_text": edited})
    assert r.status_code == 200 and "Approved" in r.text
    assert c.get(f"/case/{case_id}/draft.txt").text.endswith("savings account.")
    assert c.get(f"/case/{case_id}/deadline.ics").text.startswith("BEGIN:VCALENDAR")
    entries = web.AUDIT.entries()
    assert [e["event"] for e in entries] == ["analysed", "approved"]
    assert entries[1]["edited_by_person"] is True
    # The log never holds the notice text or personal details.
    log = Path(web.AUDIT.path).read_text()
    assert "Rahul" not in log and "QQUPG1681H" not in log and "CPC/" not in log


def test_page_escapes_html_in_the_notice(client):
    c, _ = client
    r = c.post("/analyse", data={"notice_text": "<script>alert(1)</script> notice u/s 143(1)"})
    assert r.status_code == 200 and "<script>alert(1)" not in r.text


def test_sample_route_and_bad_paths(client):
    c, _ = client
    assert c.get("/sample/synthetic/case_001").status_code == 200
    assert c.get("/sample/synthetic/..%2Fetc").status_code == 404
    assert c.get("/sample/other/case_001").status_code == 404


def test_reject_records_audit_and_blocks_download(client):
    c, web = client
    c.get("/sample/synthetic/case_001")
    case_id = next(iter(web.CASES))
    c.post(f"/case/{case_id}/decide", data={"choice": "reject", "response_text": "x"})
    assert c.get(f"/case/{case_id}/draft.txt").status_code == 404
    assert web.AUDIT.entries()[-1]["event"] == "rejected"


def test_empty_notice_is_a_clear_error(client):
    c, _ = client
    r = c.post("/analyse", data={"notice_text": "  "})
    assert r.status_code == 400
