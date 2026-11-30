from __future__ import annotations

from email.message import EmailMessage
import importlib.util
import json
import socket
from datetime import date, timedelta
from pathlib import Path

import pymupdf
import pytest

from app.core.config import load_config, save_config

from app.core.network_guard import scan_cloud_ai_indicators
from tests.conftest import _paths_overlap, _resolve_outside_project_basetemp
from tests.mock_lm_studio import MockLMStudioServer


def _get_unused_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def mock_lm():
    srv = MockLMStudioServer().start()
    try:
        yield srv
    finally:
        srv.stop()


def test_conftest_fallback_basetemp_stays_outside_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    project_root = Path(__file__).resolve().parents[2]
    # Simulate scripts/env.sh pointing TMPDIR inside PROJECT_ROOT/.toolchains/tmp AND missing external volume root
    monkeypatch.setenv("TMPDIR", str(project_root / ".toolchains" / "tmp"))
    missing_ext = tmp_path / "missing_ext_volume"

    resolved = _resolve_outside_project_basetemp(project_root=project_root, ext_root=missing_ext)
    assert not _paths_overlap(resolved, project_root), f"Fallback basetemp '{resolved}' overlaps '{project_root}'"


def test_phase5_static_no_openai_sdk_and_network_guard_only(isolated_env):
    client = isolated_env["client"]
    project_root = Path(__file__).resolve().parents[2]
    pyproject_text = (project_root / "backend" / "pyproject.toml").read_text(encoding="utf-8")

    # 1. Zero cloud AI SDK package or imports
    assert "openai" not in pyproject_text.lower()
    assert importlib.util.find_spec("openai") is None

    cloud_found, findings = scan_cloud_ai_indicators(project_root=project_root)
    assert cloud_found is False, f"Cloud AI indicators found: {findings}"

    # 2. Verify network audit reports Phase 5 local AI guard cleanly
    audit = client.get("/api/system/network-audit").json()
    assert audit["cloud_ai_present"] is False
    assert audit["local_ai_channel_policy"]["channel"] == "local_lm_studio"
    assert audit["local_ai_channel_policy"]["uses_httpx_via_network_guard"] is True
    assert audit["local_ai_channel_policy"]["openai_sdk_installed"] is False

    # 3. Settings reject non-loopback or wrong URLs via OutboundNetworkBlockedError
    for bad_url in (
        "https://api.openai.com/v1",
        "http://192.168.1.25:1234/v1",
        "http://evil.example:1234/v1",
    ):
        resp = client.patch("/api/ai/settings", json={"lm_studio_url": bad_url})
        assert resp.status_code == 400, f"Expected 400 for bad URL {bad_url}, got {resp.status_code}"


def test_ai_unavailable_when_lm_studio_stopped_or_vault_offline_leaves_zero_partial_state(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]

    docs = client.get("/api/documents").json()
    oa_doc = next(d for d in docs if "Office Action" in d["document_type"])
    initial_doc_count = len(docs)
    initial_vault_files = sorted(p.relative_to(vault_path).as_posix() for p in vault_path.rglob("*") if p.is_file())

    # 1. LM Studio stopped / unused port -> clear "AI unavailable", zero partial records
    dead_port = _get_unused_loopback_port()
    st_res = client.patch("/api/ai/settings", json={"lm_studio_url": f"http://127.0.0.1:{dead_port}/v1"})
    assert st_res.status_code == 200
    st = st_res.json()
    assert st["available"] is False
    assert st["state"] == "lm_studio_offline"
    assert "ai unavailable" in st["message"].lower()

    fail_an = client.post(f"/api/ai/documents/{oa_doc['id']}/analyze", json={"analysis_type": "office_action_review"})
    assert fail_an.status_code == 503
    assert fail_an.json()["detail"]["code"] == "ai_unavailable"

    fail_em = client.post(
        "/api/ai/quotations/extract-email-text",
        json={"email_text": "Cascadia quote EUR 3350 for EPO regional phase", "subject": "EPO Quote"},
    )
    assert fail_em.status_code == 503
    assert fail_em.json()["detail"]["code"] == "ai_unavailable"
    assert client.get("/api/ai/analyses").json() == []
    assert client.get("/api/ai/drafts").json() == []
    assert len(client.get("/api/documents").json()) == initial_doc_count

    # 2. Point to mock LM Studio -> empty models & disabled states handled cleanly
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url})
    mock_lm.state.mode = "empty_models"
    st_empty = client.get("/api/ai/status").json()
    assert st_empty["available"] is False
    assert st_empty["state"] == "no_model_loaded"
    mock_lm.state.mode = "online"

    client.patch("/api/ai/settings", json={"ai_enabled": False})
    st_disabled = client.get("/api/ai/status").json()
    assert st_disabled["available"] is False
    assert st_disabled["state"] == "disabled"
    req_before_dis = len(mock_lm.state.requests)
    assert client.post(f"/api/ai/documents/{oa_doc['id']}/analyze", json={"analysis_type": "general_summary"}).status_code == 503
    assert len(mock_lm.state.requests) == req_before_dis  # Zero network calls when disabled
    client.patch("/api/ai/settings", json={"ai_enabled": True})

    # 3. Excluded document (`exclude_from_ai_index=True`) never touches LM Studio
    client.patch(f"/api/documents/{oa_doc['id']}", json={"exclude_from_ai_index": True})
    req_before_excl = len(mock_lm.state.requests)
    excl_res = client.post(f"/api/ai/documents/{oa_doc['id']}/analyze", json={"analysis_type": "office_action_review"})
    assert excl_res.status_code == 403
    assert len(mock_lm.state.requests) == req_before_excl
    client.patch(f"/api/documents/{oa_doc['id']}", json={"exclude_from_ai_index": False})

    # 4. External Vault disconnected while LM Studio IS running -> clear "vault_offline" + zero calls to LM Studio
    parked_vault = vault_path.with_name("Patent_Vault_DISCONNECTED")
    vault_path.rename(parked_vault)
    try:
        req_before_vault_off = len(mock_lm.state.requests)
        voff = client.get("/api/ai/status").json()
        assert voff["available"] is False
        assert voff["state"] == "vault_offline"
        assert "ai unavailable" in voff["message"].lower()

        voff_an = client.post(f"/api/ai/documents/{oa_doc['id']}/analyze", json={"analysis_type": "office_action_review"})
        assert voff_an.status_code == 503
        assert voff_an.json()["detail"]["code"] == "ai_unavailable"
        assert len(mock_lm.state.requests) == req_before_vault_off
    finally:
        parked_vault.rename(vault_path)

    # 5. Mid-request LM Studio HTTP 500 during email extraction -> leaves ZERO orphan files in Vault or DB rows
    mock_lm.state.mode = "error_500"
    err_em = client.post(
        "/api/ai/quotations/extract-email-text",
        json={
            "email_text": "Cascadia Biotech IP LLP Quote: Official Fee EUR 2,200 + Attorney Fee EUR 1,150 = EUR 3,350",
            "subject": "EPO Quote 500 Failure Test",
            "sender": "erostova@cascadiaip.example",
        },
    )
    assert err_em.status_code == 503
    assert client.get("/api/ai/analyses").json() == []
    assert client.get("/api/ai/drafts").json() == []
    assert len(client.get("/api/documents").json()) == initial_doc_count
    after_vault_files = sorted(p.relative_to(vault_path).as_posix() for p in vault_path.rglob("*") if p.is_file())
    assert after_vault_files == initial_vault_files


def test_document_analysis_and_provisional_deadline_verification_workflow(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})

    st = client.get("/api/ai/status").json()
    assert st["available"] is True
    assert st["state"] == "online"

    oa_doc = next(d for d in client.get("/api/documents").json() if "Office Action" in d["document_type"])
    initial_deadlines = client.get("/api/deadlines").json()

    an_res = client.post(
        f"/api/ai/documents/{oa_doc['id']}/analyze",
        json={"analysis_type": "office_action_review", "custom_prompt": "Check response date"},
    )
    assert an_res.status_code == 200, an_res.text
    analysis = an_res.json()
    assert analysis["model_name"] == mock_lm.state.model_id
    assert len(analysis["citations"]) >= 1
    assert len(analysis["drafts"]) == 1

    draft = analysis["drafts"][0]
    assert draft["target_entity_type"] == "deadline"
    assert draft["review_status"] == "pending_review"
    assert draft["proposed_payload"]["source_type"] == "ai_extracted"
    assert draft["proposed_payload"]["verification_status"] == "provisional"

    # AI analysis MUST NOT automatically insert rows into deadlines
    assert len(client.get("/api/deadlines").json()) == len(initial_deadlines)

    # Committing the AI deadline draft creates a strictly PROVISIONAL ai_extracted deadline
    commit_res = client.post(
        f"/api/ai/drafts/{draft['id']}/verify",
        json={"overrides": {"due_date": "2027-02-22"}},
    )
    assert commit_res.status_code == 200, commit_res.text
    committed = commit_res.json()
    assert committed["review_status"] == "committed_provisional"
    created_dl = committed["created_record"]
    assert created_dl["source_type"] == "ai_extracted"
    assert created_dl["verification_status"] == "provisional"
    assert created_dl["verified_at"] is None
    assert created_dl["due_date"] == "2027-02-22"

    # Explicit user verification promotes and locks the deadline
    ver_res = client.post(f"/api/deadlines/{created_dl['id']}/verify")
    assert ver_res.status_code == 200
    assert ver_res.json()["verification_status"] == "verified"

    # Re-committing or rejecting an already processed draft fails cleanly
    assert client.post(f"/api/ai/drafts/{draft['id']}/verify", json={}).status_code == 400
    assert client.post(f"/api/ai/drafts/{draft['id']}/reject", json={}).status_code == 400


def test_pdf_and_email_quotation_extraction_verification_and_usd_comparison(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})

    initial_quotes = client.get("/api/financials/quotations").json()
    ep_app = next(
        a for a in client.get("/api/applications").json() if a["jurisdiction_code"] == "EPO" and a["application_type"] == "national_phase"
    )
    sg_app = next(a for a in client.get("/api/applications").json() if a["jurisdiction_code"] == "IPOS")
    q_pdf = next(d for d in client.get("/api/documents").json() if d["document_type"] == "Quotation")

    # 1. Extract from Vault PDF -> strictly provisional draft
    pdf_ext = client.post(
        "/api/ai/quotations/extract-pdf",
        json={"document_id": q_pdf["id"], "application_id": ep_app["id"]},
    )
    assert pdf_ext.status_code == 200, pdf_ext.text
    pdf_draft = next(dr for dr in pdf_ext.json()["drafts"] if dr["target_entity_type"] == "quotation")
    assert pdf_draft["review_status"] == "pending_review"

    # 2. Extract from uploaded .eml file -> archived in Vault + SHA-256 + FTS5 + strictly provisional draft
    eml_raw = (
        b"From: Dr. Elena Rostova <erostova@cascadiaip.example>\r\n"
        b"Subject: EPO Regional Phase Fee Quote - Cascadia Biotech IP LLP\r\n"
        b"Date: Sun, 15 Nov 2026 10:00:00 -0800\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
        b"Hello IP team,\r\n"
        b"EPO Regional Phase Fee Quote: Official Fee EUR 2,200.00 + Attorney Fee EUR 1,150.00 = EUR 3,350.00.\r\n"
        b"Please confirm instructions by 2027-01-25.\r\n"
    )
    eml_res = client.post(
        "/api/ai/quotations/extract-email",
        files={"file": ("cascadia_epo_quote.eml", eml_raw, "message/rfc822")},
        data={"application_id": str(ep_app["id"])},
    )
    assert eml_res.status_code == 200, eml_res.text
    eml_doc_id = eml_res.json()["document_id"]
    eml_q_draft = next(dr for dr in eml_res.json()["drafts"] if dr["target_entity_type"] == "quotation")
    assert eml_q_draft["review_status"] == "pending_review"
    assert eml_q_draft["proposed_payload"]["unverified"] is True

    # Verify archived .eml integrity and FTS5 searchability
    sha_chk = client.post(f"/api/documents/{eml_doc_id}/verify").json()
    assert sha_chk["valid"] is True
    fts_hits = client.get("/api/documents", params={"q": "Cascadia Regional Phase"}).json()
    assert any(d["id"] == eml_doc_id for d in fts_hits)

    # 3. Extract from pasted email text -> kept strictly provisional (unverified)
    pasted_res = client.post(
        "/api/ai/quotations/extract-email-text",
        json={
            "subject": "Singapore IPOS Examination Quote",
            "sender": "wmtan@pacrimip.example",
            "application_id": sg_app["id"],
            "email_text": "Pacific Rim IP Associates Singapore quote: Official SGD 1,650 + Attorney SGD 1,100 = SGD 2,750.",
        },
    )
    assert pasted_res.status_code == 200, pasted_res.text

    # NONE of the 3 extractions were auto-committed into quotations ledger!
    assert len(client.get("/api/financials/quotations").json()) == len(initial_quotes)

    # 4. Reject the redundant PDF draft
    rej = client.post(f"/api/ai/drafts/{pdf_draft['id']}/reject", json={"reason": "Duplicate of existing quote"})
    assert rej.status_code == 200
    assert rej.json()["review_status"] == "rejected"

    # 5. Verify & commit the Cascadia .eml quotation draft into Financial Ledger
    cascadia_firm = next(f for f in client.get("/api/law-firms").json() if "Cascadia" in f["name"])
    ver_q = client.post(
        f"/api/ai/drafts/{eml_q_draft['id']}/verify",
        json={"overrides": {"law_firm_id": cascadia_firm["id"]}},
    )
    assert ver_q.status_code == 200, ver_q.text
    created_q = ver_q.json()["created_record"]
    assert created_q["currency"] == "EUR"
    assert created_q["total_original"] == 3350.0
    assert created_q["total_usd"] == 3634.75  # 3350 * 1.085 seeded historical EUR/USD rate
    assert created_q["source_document_id"] == eml_doc_id

    # 6. Compare EPO quotations side-by-side in USD + verify unverified pasted draft remains separated
    cmp_ep = client.get("/api/financials/quotations/compare", params={"jurisdiction_code": "EPO"}).json()
    assert cmp_ep["quotation_count"] == 2
    assert cmp_ep["lowest_total_usd"] == 3634.75
    assert cmp_ep["highest_total_usd"] == 4340.0
    assert cmp_ep["spread_usd"] == 705.25
    lowest = next(q for q in cmp_ep["quotations"] if q["is_lowest"])
    assert lowest["id"] == created_q["id"]
    higher = next(q for q in cmp_ep["quotations"] if not q["is_lowest"])
    assert higher["delta_from_lowest_usd"] == 705.25

    cmp_all = client.get("/api/financials/quotations/compare").json()
    assert cmp_all["provisional_ai_draft_count"] >= 1
    assert all(d["unverified"] is True for d in cmp_all["provisional_ai_drafts"])
    # Provisional draft (SGD 2,750 ~ USD 2,048.75) MUST NOT affect verified lowest_total_usd!
    assert cmp_all["lowest_total_usd"] == 3634.75


def test_future_expenditure_forecasting_assumptions_and_scenarios(isolated_env):
    client = isolated_env["client"]

    # 1. Seeded assumptions cover all 8 jurisdictions cleanly in USD & original currencies
    assumptions = client.get("/api/forecast/assumptions").json()
    jurs = {a["jurisdiction_code"] for a in assumptions}
    assert {"USPTO", "EPO", "CIPO", "WIPO", "IPOS", "CNIPA", "IPVN", "IPIN"}.issubset(jurs)

    # Create + update + delete custom assumption
    new_asmp = client.post(
        "/api/forecast/assumptions",
        json={
            "jurisdiction_code": "EPO",
            "stage": "Oral Proceedings Defense",
            "description": "Fictional EPO opposition/exam oral hearing reserve",
            "currency": "EUR",
            "estimated_amount_original": 4500,
        },
    )
    assert new_asmp.status_code == 201
    aid = new_asmp.json()["id"]
    assert new_asmp.json()["estimated_amount_usd"] > 4500.0
    assert client.patch(f"/api/forecast/assumptions/{aid}", json={"estimated_amount_original": 5000}).status_code == 200
    assert client.delete(f"/api/forecast/assumptions/{aid}").status_code == 200

    # 2. Seeded Baseline scenario summary check
    scenarios = client.get("/api/forecast/scenarios").json()
    assert len(scenarios) >= 1
    baseline = next(s for s in scenarios if s["is_baseline"])
    base_sum = client.get(f"/api/forecast/scenarios/{baseline['id']}/summary").json()
    assert base_sum["base_currency"] == "USD"
    assert base_sum["totals_usd"]["item_count"] >= 10
    assert base_sum["totals_usd"]["weighted_usd"] > 0
    assert len(base_sum["by_year"]) >= 1
    assert len(base_sum["by_jurisdiction"]) >= 3

    # 3. Create 1.25x Conservative Scenario, generate, add/edit/delete manual line, compare in USD
    cons = client.post(
        "/api/forecast/scenarios",
        json={"name": "Conservative Buffer 1.25x", "horizon_years": 5, "is_baseline": False},
    ).json()
    gen = client.post(
        f"/api/forecast/scenarios/{cons['id']}/generate",
        json={"replace_existing": True, "cost_multiplier": 1.25},
    ).json()
    assert gen["totals_usd"]["weighted_usd"] > base_sum["totals_usd"]["weighted_usd"]

    proj_dt = (date.today() + timedelta(days=200)).isoformat()
    added_sum = client.post(
        f"/api/forecast/scenarios/{cons['id']}/items",
        json={
            "jurisdiction_code": "IPOS",
            "stage": "Custom FTO Clearance",
            "projected_date": proj_dt,
            "currency": "SGD",
            "estimated_original": 2000,
            "probability_pct": 50,
            "notes": "Fictional freedom-to-operate check",
        },
    ).json()
    custom_it = next(i for i in added_sum["items"] if i["stage"] == "Custom FTO Clearance")
    assert custom_it["currency"] == "SGD"
    assert custom_it["estimated_usd"] == 1490.0  # 2000 * 0.745
    assert custom_it["weighted_usd"] == 745.0   # 50% prob

    # Update & delete item
    assert client.patch(f"/api/forecast/items/{custom_it['id']}", json={"probability_pct": 80}).status_code == 200
    assert client.delete(f"/api/forecast/items/{custom_it['id']}").status_code == 200

    # Compare scenarios
    cmp = client.get("/api/forecast/scenarios/compare").json()
    assert cmp["base_currency"] == "USD"
    assert len(cmp["scenarios"]) == 2
    assert len(cmp["yearly_comparison"]) >= 1


def test_ai_deadline_draft_unparseable_date_stays_empty_until_user_enters_date(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})
    oa_doc = next(d for d in client.get("/api/documents").json() if "Office Action" in d["document_type"])

    mock_lm.state.mode = "unparseable_deadline_date"
    an_res = client.post(
        f"/api/ai/documents/{oa_doc['id']}/analyze",
        json={"analysis_type": "extract_deadlines"},
    )
    assert an_res.status_code == 200, an_res.text
    draft = an_res.json()["drafts"][0]
    assert draft["proposed_payload"]["due_date"] is None
    assert draft["proposed_payload"]["raw_due_date_text"] == "TBD - 3 months from mailing"

    # Must NOT accept without an explicit user-supplied date (never silently defaults to today!)
    rejected_accept = client.post(f"/api/ai/drafts/{draft['id']}/verify", json={})
    assert rejected_accept.status_code == 400
    assert "due date" in rejected_accept.json()["detail"].lower()

    # Supplying explicit date succeeds as provisional deadline
    accepted = client.post(
        f"/api/ai/drafts/{draft['id']}/verify",
        json={"overrides": {"due_date": "2027-07-01"}},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["created_record"]["due_date"] == "2027-07-01"
    assert accepted.json()["created_record"]["verification_status"] == "provisional"


def test_long_document_records_and_reports_truncation_coverage(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})

    # Build a multi-page PDF exceeding MAX_CONTEXT_CHARS (16,000 chars)
    pdf_doc = pymupdf.open()
    for pno in range(1, 5):
        page = pdf_doc.new_page()
        header = f"FICTIONAL LONG PATENT DOCUMENT PAGE {pno} - SHORTENED STATUTORY PERIOD CHECK\n"
        lines = [header] + [f"Page {pno} line {idx}: Enzyme hydrolase disclosure clause XYZ-{pno}-{idx} with extended technical text padding for buffer limit test." for idx in range(55)]
        y = 40
        for line in lines:
            page.insert_text((36, y), line, fontsize=8)
            y += 13
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    up = client.post(
        "/api/documents/upload",
        files={"file": ("long_patent_spec_fictional.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Long Multi-Page Patent Specification", "document_type": "Filing"},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["document"]["id"]

    an_res = client.post(
        f"/api/ai/documents/{doc_id}/analyze",
        json={"analysis_type": "office_action_review"},
    )
    assert an_res.status_code == 200, an_res.text
    body = an_res.json()
    cov = body["coverage"]
    assert cov is not None
    assert cov["truncated"] is True
    assert cov["analyzed_chars"] < cov["total_chars"]
    assert cov["total_pages"] == 4
    assert cov["analyzed_page_end"] <= 4
    assert "analyzed first" in cov["summary"].lower()
    assert "pages" in cov["summary"].lower()
    assert any("truncated" in w.lower() for w in body["warnings"])
    assert body["drafts"][0]["coverage"]["truncated"] is True
    assert body["drafts"][0]["proposed_payload"]["coverage_summary"] == cov["summary"]


def test_unparseable_model_reply_marks_extraction_failed_with_warning(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})
    oa_doc = next(d for d in client.get("/api/documents").json() if "Office Action" in d["document_type"])

    mock_lm.state.mode = "invalid_json"

    an_res = client.post(
        f"/api/ai/documents/{oa_doc['id']}/analyze",
        json={"analysis_type": "office_action_review"},
    )
    assert an_res.status_code == 200, an_res.text
    an_body = an_res.json()
    assert an_body["extraction_status"] == "extraction_failed"
    assert an_body["drafts"] == []
    assert any("extraction_failed" in w or "not valid structured json" in w.lower() for w in an_body["warnings"])

    # Email extraction must ALSO mark extraction_failed and NOT invent a $0 skeleton quotation draft
    em_res = client.post(
        "/api/ai/quotations/extract-email-text",
        json={
            "subject": "Unparseable Quote Reply Test",
            "email_text": "Fee estimate EUR 2,000 for EPO filing",
        },
    )
    assert em_res.status_code == 200, em_res.text
    em_body = em_res.json()
    assert em_body["extraction_status"] == "extraction_failed"
    assert em_body["drafts"] == []
    assert any("extraction_failed" in w for w in em_body["warnings"])


def test_eml_with_pdf_attachment_surfaces_notice_naming_attachments(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    client.patch("/api/ai/settings", json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True})

    msg = EmailMessage()
    msg["From"] = "counsel@cascadiabiotech.example"
    msg["To"] = "ip@samplebio.example"
    msg["Subject"] = "Cascadia Biotech IP LLP Quote Attached"
    msg.set_content("Please see the attached quotation PDF for details (EUR 3,350 estimate referenced by Cascadia).")
    msg.add_attachment(
        b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n",
        maintype="application",
        subtype="pdf",
        filename="Cascadia_EPO_Quote_2026.pdf",
    )

    res = client.post(
        "/api/ai/quotations/extract-email",
        files={"file": ("quote_with_pdf.eml", msg.as_bytes(), "message/rfc822")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["pdf_attachments"] == ["Cascadia_EPO_Quote_2026.pdf"]
    assert any("Cascadia_EPO_Quote_2026.pdf" in w and "Extract Quotation" in w for w in body["warnings"])


def test_lm_studio_timeout_reports_timed_out_not_unavailable(
    isolated_env, mock_lm: MockLMStudioServer
):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]
    client.patch(
        "/api/ai/settings",
        json={"lm_studio_url": mock_lm.base_url, "ai_enabled": True, "ai_timeout_seconds": 5.0},
    )
    # Set short timeout directly in config so chat completion triggers ReadTimeout reliably while /v1/models succeeds
    cfg = load_config()
    cfg.ai_timeout_seconds = 0.2
    save_config(cfg)

    oa_doc = next(d for d in client.get("/api/documents").json() if "Office Action" in d["document_type"])
    initial_doc_count = len(client.get("/api/documents").json())
    initial_vault_files = sorted(p.relative_to(vault_path).as_posix() for p in vault_path.rglob("*") if p.is_file())

    # 1. Chat timeout reports HTTP 504 + "timed out" (and NOT "unavailable") with zero partial state
    mock_lm.state.mode = "slow_timeout"
    mock_lm.state.slow_delay_seconds = 0.8
    t_chat = client.post(
        f"/api/ai/documents/{oa_doc['id']}/analyze",
        json={"analysis_type": "office_action_review"},
    )
    assert t_chat.status_code == 504
    detail = t_chat.json()["detail"]
    assert detail["code"] == "ai_timeout"
    assert detail["state"] == "lm_studio_timeout"
    assert "timed out" in detail["message"].lower()
    assert "unavailable" not in detail["message"].lower()

    t_email = client.post(
        "/api/ai/quotations/extract-email-text",
        json={"email_text": "Cascadia quote EUR 3,350", "subject": "Timeout Test"},
    )
    assert t_email.status_code == 504
    assert "timed out" in t_email.json()["detail"]["message"].lower()
    assert "unavailable" not in t_email.json()["detail"]["message"].lower()
    assert client.get("/api/ai/analyses").json() == []
    assert len(client.get("/api/documents").json()) == initial_doc_count
    assert sorted(p.relative_to(vault_path).as_posix() for p in vault_path.rglob("*") if p.is_file()) == initial_vault_files

    # 2. /v1/models health-check timeout also reports lm_studio_timeout & "timed out" (NOT "unavailable")
    mock_lm.state.mode = "models_timeout"
    st_to = client.get("/api/ai/status").json()
    assert st_to["available"] is False
    assert st_to["state"] == "lm_studio_timeout"
    assert "timed out" in st_to["message"].lower()
    assert "unavailable" not in st_to["message"].lower()


def test_generate_forecast_requires_assumptions_and_never_auto_seeds_fictional_benchmarks(isolated_env):
    client = isolated_env["client"]

    # Remove all pre-seeded sample assumptions cleanly
    for item in client.get("/api/forecast/assumptions").json():
        assert client.delete(f"/api/forecast/assumptions/{item['id']}").status_code == 200
    assert client.get("/api/forecast/assumptions").json() == []

    sc = client.post(
        "/api/forecast/scenarios",
        json={"name": "Clean Go-Live Scenario", "horizon_years": 3, "is_baseline": False},
    )
    assert sc.status_code == 201
    scenario_id = sc.json()["id"]

    # Generating with empty assumptions must NOT silently auto-seed fictional benchmarks
    gen = client.post(
        f"/api/forecast/scenarios/{scenario_id}/generate",
        json={"replace_existing": True, "cost_multiplier": 1.0},
    )
    assert gen.status_code == 400
    detail = gen.json()["detail"]
    assert "add your jurisdiction cost assumptions first" in detail.lower()
    assert "load fictional example costs" in detail.lower()
    assert client.get("/api/forecast/assumptions").json() == []

    # Manual seed endpoint remains available only when explicitly invoked
    manual_seed = client.post("/api/forecast/assumptions/seed-defaults")
    assert manual_seed.status_code == 200
    assert len(client.get("/api/forecast/assumptions").json()) >= 8
