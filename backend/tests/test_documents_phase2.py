from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pymupdf
from sqlalchemy import func, select

from app.core.config import load_config, save_config
from app.models.documents_system import Document


def _make_native_pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for idx, line in enumerate(lines):
        page.insert_text((50, 72 + idx * 24), line, fontsize=14, color=(0, 0, 0))
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_image_only_pdf_bytes(lines: list[str]) -> bytes:
    src = pymupdf.open()
    src_page = src.new_page(width=1000, height=700)
    for idx, line in enumerate(lines):
        src_page.insert_text((60, 110 + idx * 52), line, fontsize=28, color=(0, 0, 0))
    png_bytes = src_page.get_pixmap(dpi=200).tobytes("png")
    src.close()

    scanned = pymupdf.open()
    page = scanned.new_page(width=595, height=416)
    page.insert_image(page.rect, stream=png_bytes)
    assert (page.get_text("text") or "").strip() == ""
    data = scanned.tobytes()
    scanned.close()
    return data


def test_pdf_upload_multi_app_linking_and_deduplication(isolated_env):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]
    db_path: Path = isolated_env["db_path"]

    # Confirm migration 0003 preserved FTS5 sync triggers on SQLite
    with sqlite3.connect(str(db_path)) as conn:
        triggers = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
        }
    assert {"trg_documents_ai", "trg_documents_ad", "trg_documents_au"}.issubset(triggers)

    families = client.get("/api/families").json()
    applications = client.get("/api/applications").json()
    assert len(families) >= 1
    assert len(applications) >= 3

    fam = families[0]
    app1, app2, app3 = applications[0], applications[1], applications[2]

    pdf_bytes = _make_native_pdf_bytes(
        [
            "FICTIONAL BIOTECH PATENT DOCUMENT",
            "Thermostable Hydrolase Formulation Alpha-42",
            "Shared evidentiary filing across multiple regional docket applications.",
        ]
    )

    pdfs_before = sorted(p for p in vault_path.rglob("*.pdf"))

    resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Fictional Shared Priority Certificate",
            "document_type": "Filing",
            "document_date": "2026-10-15",
            "tags": "priority,certified,fictional",
            "notes": "Linked across two filings without duplicating PDF storage",
            "family_ids_json": json.dumps([fam["id"]]),
            "application_ids_json": json.dumps([app1["id"], app2["id"]]),
        },
        files={"file": ("fictional_priority_cert.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 201, resp.text
    payload = resp.json()
    assert payload["duplicate_linked"] is False
    doc = payload["document"]
    assert len(doc["links"]) == 3
    assert doc["chunk_count"] >= 1
    assert doc["lm_studio_ready"] is True

    pdfs_after_first = sorted(p for p in vault_path.rglob("*.pdf"))
    assert len(pdfs_after_first) == len(pdfs_before) + 1

    # Both applications reflect the linked document without file duplication
    for target_app in (app1, app2):
        detail = client.get(f"/api/applications/{target_app['id']}").json()
        linked_ids = [d["id"] for d in detail["linked_documents"]]
        assert doc["id"] in linked_ids

    # Re-uploading identical bytes without link_existing_on_duplicate triggers 409 conflict
    dup_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Duplicate Upload Attempt",
            "document_type": "Filing",
            "application_ids_json": json.dumps([app3["id"]]),
        },
        files={"file": ("duplicate_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["detail"]["error"] == "duplicate_file"
    assert dup_resp.json()["detail"]["existing_document_id"] == doc["id"]

    # Re-uploading with link_existing_on_duplicate=true attaches app3 without adding a second PDF file
    relink_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Duplicate Upload Relinked",
            "document_type": "Filing",
            "application_ids_json": json.dumps([app3["id"]]),
            "link_existing_on_duplicate": "true",
        },
        files={"file": ("duplicate_copy.pdf", pdf_bytes, "application/pdf")},
    )
    assert relink_resp.status_code == 201, relink_resp.text
    relink_payload = relink_resp.json()
    assert relink_payload["duplicate_linked"] is True
    assert relink_payload["document"]["id"] == doc["id"]
    assert relink_payload["document"]["vault_relative_path"] == doc["vault_relative_path"]

    app3_detail = client.get(f"/api/applications/{app3['id']}").json()
    assert doc["id"] in [d["id"] for d in app3_detail["linked_documents"]]

    pdfs_after_relink = sorted(p for p in vault_path.rglob("*.pdf"))
    assert len(pdfs_after_relink) == len(pdfs_after_first)


def test_scanned_pdf_local_vision_ocr_and_fts5_search(isolated_env):
    client = isolated_env["client"]
    applications = client.get("/api/applications").json()
    app1 = applications[0]

    scanned_pdf = _make_scanned_image_only_pdf_bytes(
        [
            "FICTIONAL SCANNED EPO NOTICE",
            "Hydrolase Variant PF-774B thermostable at 78 C",
            "Sample scanned examination communication for offline Vision OCR.",
        ]
    )

    upload_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Fictional Scanned EPO Communication",
            "document_type": "Office Action",
            "application_ids_json": json.dumps([app1["id"]]),
        },
        files={"file": ("fictional_scanned_epo_notice.pdf", scanned_pdf, "application/pdf")},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    doc = upload_resp.json()["document"]

    assert doc["ocr_applied"] is True
    assert doc["extraction_method"] == "vision_ocr"
    assert "PF-774B" in doc["extracted_text"]
    assert doc["chunk_count"] >= 1

    # Query SQLite FTS5 offline search
    search_resp = client.get("/api/documents", params={"q": "PF-774B"})
    assert search_resp.status_code == 200
    hits = search_resp.json()
    matched = [h for h in hits if h["id"] == doc["id"]]
    assert len(matched) == 1
    assert matched[0]["matched_page"] == 1
    assert "[[MATCH]]" in (matched[0]["snippet"] or "")

    # Integrated PDF page image endpoint renders valid PNG bytes
    page_resp = client.get(f"/api/documents/{doc['id']}/pages/1", params={"dpi": 150})
    assert page_resp.status_code == 200
    assert page_resp.headers["content-type"] == "image/png"
    assert page_resp.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_document_versioning_preserves_original_files(isolated_env):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]
    applications = client.get("/api/applications").json()
    app1 = applications[0]

    v1_bytes = _make_native_pdf_bytes(
        [
            "USPTO Office Action Version 1",
            "Initial rejection reference for enzyme formulation PF-001.",
        ]
    )
    v1_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "USPTO Non-Final Office Action",
            "document_type": "Office Action",
            "application_ids_json": json.dumps([app1["id"]]),
        },
        files={"file": ("uspto_oa_v1.pdf", v1_bytes, "application/pdf")},
    )
    assert v1_resp.status_code == 201
    v1_doc = v1_resp.json()["document"]
    v1_id = v1_doc["id"]
    v1_sha = v1_doc["sha256_hash"]
    v1_disk_path = vault_path / v1_doc["vault_relative_path"]
    assert v1_disk_path.exists()

    v2_bytes = _make_native_pdf_bytes(
        [
            "USPTO Office Action Version 2 - Marked Up Copy",
            "Added examiner interview annotations RE: V2_UNIQUE_CLAIM_ANCHOR.",
        ]
    )
    v2_resp = client.post(
        f"/api/documents/{v1_id}/versions",
        data={"notes": "Uploaded annotated examiner interview copy"},
        files={"file": ("uspto_oa_v2.pdf", v2_bytes, "application/pdf")},
    )
    assert v2_resp.status_code == 201, v2_resp.text
    v2_doc = v2_resp.json()

    assert v2_doc["version_number"] == 2
    assert v2_doc["is_latest_version"] is True
    assert v2_doc["parent_document_id"] == v1_id
    assert len(v2_doc["versions"]) == 2
    assert any(
        l["entity_type"] == "patent_application" and l["entity_id"] == app1["id"]
        for l in v2_doc["links"]
    )

    # Original v1 file on disk remains completely untouched with identical SHA-256
    assert v1_disk_path.exists()
    assert hashlib.sha256(v1_disk_path.read_bytes()).hexdigest() == v1_sha
    v1_detail = client.get(f"/api/documents/{v1_id}").json()
    assert v1_detail["is_latest_version"] is False

    latest_list = client.get("/api/documents", params={"latest_only": "true"}).json()
    latest_ids = {d["id"] for d in latest_list}
    assert v2_doc["id"] in latest_ids
    assert v1_id not in latest_ids

    all_list = client.get("/api/documents", params={"latest_only": "false"}).json()
    all_ids = {d["id"] for d in all_list}
    assert v2_doc["id"] in all_ids
    assert v1_id in all_ids


def test_sha256_integrity_verification_detects_tampering(isolated_env):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]

    ok_report = client.post("/api/documents/verify-all").json()
    assert ok_report["all_valid"] is True
    assert ok_report["invalid_count"] == 0
    assert ok_report["total_documents"] >= 3

    target_doc = client.get("/api/documents").json()[0]
    target_file = vault_path / target_doc["vault_relative_path"]
    assert target_file.exists()

    with target_file.open("ab") as f:
        f.write(b"TAMPER")

    single = client.post(f"/api/documents/{target_doc['id']}/verify").json()
    assert single["valid"] is False
    assert single["issue"] == "sha256_mismatch"

    full = client.post("/api/documents/verify-all").json()
    assert full["all_valid"] is False
    assert full["invalid_count"] == 1


def test_vault_offline_blocks_document_uploads_and_edits_while_preserving_search(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    applications = client.get("/api/applications").json()
    app1, app2 = applications[0], applications[1]

    pdf_bytes = _make_native_pdf_bytes(
        [
            "Offline Search Continuity Notice",
            "Indexed token PFOFFLINE991 remains searchable via local SQLite FTS5.",
        ]
    )
    up_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Offline Search Resilience Doc",
            "document_type": "Correspondence",
            "application_ids_json": json.dumps([app1["id"]]),
        },
        files={"file": ("offline_resilience.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_resp.status_code == 201
    doc_id = up_resp.json()["document"]["id"]

    with SessionFactory() as db:
        count_before = db.execute(select(func.count(Document.id))).scalar_one()

    cfg = load_config()
    orig_vault = cfg.vault_path
    fake_unmounted = Path("/Volumes/PHASE2_DISCONNECTED_UNIT_TEST/Vault")
    cfg.vault_path = str(fake_unmounted)
    save_config(cfg)

    try:
        another_pdf = _make_native_pdf_bytes(["Should be blocked while vault offline"])

        assert (
            client.post(
                "/api/documents/upload",
                data={"title": "Blocked Upload", "document_type": "Other"},
                files={"file": ("blocked.pdf", another_pdf, "application/pdf")},
            ).status_code
            == 503
        )
        assert (
            client.patch(f"/api/documents/{doc_id}", json={"title": "Blocked Rename"}).status_code
            == 503
        )
        assert (
            client.post(
                f"/api/documents/{doc_id}/versions",
                files={"file": ("blocked_v2.pdf", another_pdf, "application/pdf")},
            ).status_code
            == 503
        )
        assert (
            client.post(
                f"/api/documents/{doc_id}/links",
                json={"family_ids": [], "application_ids": [app2["id"]]},
            ).status_code
            == 503
        )
        assert client.post(f"/api/documents/{doc_id}/ocr").status_code == 503
        assert client.get(f"/api/documents/{doc_id}/pages/1").status_code == 503
        assert client.post(f"/api/documents/{doc_id}/verify").status_code == 503

        # Ensure no stub directory was created and DB record count did not change
        assert not fake_unmounted.parent.exists()
        with SessionFactory() as db:
            count_after = db.execute(select(func.count(Document.id))).scalar_one()
        assert count_after == count_before

        # Full-text search in SQLite FTS5 MUST remain operational offline
        search_resp = client.get("/api/documents", params={"q": "PFOFFLINE991"})
        assert search_resp.status_code == 200
        assert any(d["id"] == doc_id for d in search_resp.json())
    finally:
        cfg.vault_path = orig_vault
        save_config(cfg)

    # Reconnection immediately restores PDF viewer rendering and SHA-256 verification
    assert client.get(f"/api/documents/{doc_id}/pages/1").status_code == 200
    verify_ok = client.post(f"/api/documents/{doc_id}/verify")
    assert verify_ok.status_code == 200
    assert verify_ok.json()["valid"] is True
