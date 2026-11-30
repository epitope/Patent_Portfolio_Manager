from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import types
import xml.sax.saxutils as xml_escape
import zipfile
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import load_config, save_config
from app.core.database import get_engine, get_session_factory
from app.core.vault import initialize_vault
from app.models.deadlines import Deadline
from app.models.documents_system import AuditLog, BackupHistory, Document
from app.models.financials import Invoice, Quotation
from app.models.portfolio import PatentApplication, PatentFamily
from app.services.backup_service import verify_backup_archive
from app.services.document_service import open_document_in_word
from app.services.docx_service import DOCX_MIME_TYPE
from app.services.folder_import_service import pick_folder_dialog


def _make_native_pdf_bytes(
    lines: list[str],
    *,
    creation_date_meta: str | None = None,
) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for idx, line in enumerate(lines):
        page.insert_text((50, 72 + idx * 24), line, fontsize=14, color=(0, 0, 0))
    if creation_date_meta is not None:
        doc.set_metadata({"creationDate": creation_date_meta, "modDate": creation_date_meta})
    else:
        doc.set_metadata({"title": "Undated Fictional Test PDF"})
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_image_only_pdf_bytes(lines: list[str]) -> bytes:
    src = pymupdf.open()
    src_page = src.new_page(width=1000, height=700)
    for idx, line in enumerate(lines):
        src_page.insert_text((60, 120 + idx * 60), line, fontsize=30, color=(0, 0, 0))
    png_bytes = src_page.get_pixmap(dpi=200).tobytes("png")
    src.close()

    scanned = pymupdf.open()
    page = scanned.new_page(width=595, height=416)
    page.insert_image(page.rect, stream=png_bytes)
    assert (page.get_text("text") or "").strip() == ""
    data = scanned.tobytes()
    scanned.close()
    return data


def _make_minimal_docx_bytes(
    paragraphs: list[str],
    *,
    table_rows: list[list[str]] | None = None,
    header_text: str | None = None,
    created_iso: str | None = None,
    pages: int = 2,
) -> bytes:
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body_parts: list[str] = []
    for para in paragraphs:
        esc = xml_escape.escape(para)
        body_parts.append(f"<w:p><w:r><w:t>{esc}</w:t></w:r></w:p>")
    if table_rows:
        rows_xml = []
        for row in table_rows:
            cells_xml = "".join(
                f"<w:tc><w:p><w:r><w:t>{xml_escape.escape(cell)}</w:t></w:r></w:p></w:tc>"
                for cell in row
            )
            rows_xml.append(f"<w:tr>{cells_xml}</w:tr>")
        body_parts.append(f"<w:tbl>{''.join(rows_xml)}</w:tbl>")

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{w_ns}"><w:body>{"".join(body_parts)}<w:sectPr/></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    app_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        f"<Pages>{pages}</Pages>"
        "</Properties>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("docProps/app.xml", app_xml)
        if header_text:
            header_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<w:hdr xmlns:w="{w_ns}"><w:p><w:r><w:t>{xml_escape.escape(header_text)}</w:t></w:r></w:p></w:hdr>'
            )
            zf.writestr("word/header1.xml", header_xml)
        if created_iso:
            core_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<cp:coreProperties '
                'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                'xmlns:dcterms="http://purl.org/dc/terms/">'
                f"<dcterms:created>{created_iso}T10:00:00Z</dcterms:created>"
                "</cp:coreProperties>"
            )
            zf.writestr("docProps/core.xml", core_xml)
    return buf.getvalue()


def _create_fictional_import_fixture(
    isolated_env,
    *,
    subfolder_name: str = "BIO-001_Fictional_Folder",
) -> dict:
    client = isolated_env["client"]
    tmp_path: Path = isolated_env["tmp_path"]

    fam_resp = client.post(
        "/api/families",
        json={
            "internal_ref": "BIO-001",
            "title": "Fictional Thermostable Protease Variants",
            "short_name": "Protease-BIO",
            "technology_area": "Industrial Enzyme Engineering",
            "earliest_priority_date": "2025-03-01",
        },
    )
    assert fam_resp.status_code == 201, fam_resp.text
    family = fam_resp.json()

    uspto_app_resp = client.post(
        "/api/applications",
        json={
            "family_id": family["id"],
            "jurisdiction_code": "USPTO",
            "application_type": "non_provisional",
            "application_number": "US 00/000,099",
            "title": "Fictional US Protease Filing",
            "filing_date": "2026-02-01",
            "status": "pending",
        },
    )
    assert uspto_app_resp.status_code == 201, uspto_app_resp.text
    uspto_app = uspto_app_resp.json()

    # Pre-upload one PDF to Vault so the folder importer detects an exact SHA-256 duplicate
    existing_pdf_bytes = _make_native_pdf_bytes(
        ["PRE-EXISTING VAULT FILE", "Sample BioLabs Inc. Priority Certificate"]
    )
    pre_up = client.post(
        "/api/documents/upload",
        data={
            "title": "Already Stored Priority Doc",
            "document_type": "Filing",
            "family_ids_json": json.dumps([family["id"]]),
        },
        files={"file": ("already_in_vault.pdf", existing_pdf_bytes, "application/pdf")},
    )
    assert pre_up.status_code == 201, pre_up.text
    existing_doc = pre_up.json()["document"]

    folder_root = tmp_path / subfolder_name
    folder_root.mkdir(parents=True, exist_ok=True)

    # Top-level files
    (folder_root / "2026-01-15_PCT_Filing_Receipt.pdf").write_bytes(
        _make_native_pdf_bytes(["WIPO PCT Electronic Receipt BIO-001"])
    )
    (folder_root / "Counsel_Email_Notes.pdf").write_bytes(
        _make_native_pdf_bytes(
            ["Forwarded correspondence from fictional outside counsel."],
            creation_date_meta="D:20260203093000Z",
        )
    )
    (folder_root / "Undated_General_Notes.pdf").write_bytes(
        _make_native_pdf_bytes(["General technical background notes without a date."], creation_date_meta=None)
    )
    (folder_root / "2026-02-10_Claims_Draft_v1.docx").write_bytes(
        _make_minimal_docx_bytes(
            ["Claim 1. A thermostable hydrolase variant BIO-001 having K118R substitution."],
            table_rows=[["Seq ID", "Activity"], ["SEQ1", "High thermostability"]],
            header_text="CONFIDENTIAL FICTIONAL WORD DRAFT",
        )
    )
    (folder_root / "CoreDate_Spec_Draft.docx").write_bytes(
        _make_minimal_docx_bytes(
            ["Draft specification text with metadata date."],
            created_iso="2026-02-20",
        )
    )
    (folder_root / "Already_In_Vault.pdf").write_bytes(existing_pdf_bytes)

    # Subfolder matching existing USPTO application + deeply nested Billing subfolder + intra-batch duplicate
    uspto_dir = folder_root / "USPTO_18_900111"
    billing_dir = uspto_dir / "Billing"
    billing_dir.mkdir(parents=True)
    (uspto_dir / "Office_Action_2026-03-01.pdf").write_bytes(
        _make_native_pdf_bytes(["FICTIONAL USPTO NON-FINAL REJECTION UNDER 35 USC 103"])
    )
    invoice_bytes = _make_native_pdf_bytes(["FICTIONAL ATTORNEY INVOICE USD 2400.00 NO AUTO ENTRY"])
    (billing_dir / "Attorney_Invoice_20260315.pdf").write_bytes(invoice_bytes)
    (billing_dir / "Attorney_Invoice_20260315_copy.pdf").write_bytes(invoice_bytes)

    # Subfolder proposing NEW EPO application + scanned PDF for OCR
    epo_dir = folder_root / "EPO_National_Phase"
    epo_dir.mkdir()
    (epo_dir / "Quotation_EP_Entry_2026-04-02.pdf").write_bytes(
        _make_native_pdf_bytes(["FICTIONAL EPO COST ESTIMATE EUR 3800"])
    )
    (epo_dir / "Scanned_EP_Notice.pdf").write_bytes(
        _make_scanned_image_only_pdf_bytes(
            [
                "FICTIONAL EPO SCANNED NOTICE",
                "Reference EPO_OCR_TOKEN_774",
                "National Phase Examination Alert",
            ]
        )
    )

    # Subfolder with non-English Vietnamese filename & content
    vn_dir = folder_root / "VN_Đơn_quốc_gia"
    vn_dir.mkdir()
    (vn_dir / "Bản_thảo_Đơn_sáng_chế_2026-05-12.docx").write_bytes(
        _make_minimal_docx_bytes(
            ["Bản thảo yêu cầu bảo hộ sáng chế enzyme chịu nhiệt BioThao99."],
        )
    )

    # Subfolder with non-English Chinese + German umlaut filenames
    cn_dir = folder_root / "CN_国家阶段"
    cn_dir.mkdir()
    (cn_dir / "审查意见_20260701.pdf").write_bytes(
        _make_native_pdf_bytes(["FICTIONAL CNIPA FIRST OFFICE ACTION REF 20260701"])
    )
    (cn_dir / "DE_Übersetzung_Rechnung_2026-08-15.pdf").write_bytes(
        _make_native_pdf_bytes(["FICTIONAL GERMAN TRANSLATION RECHNUNG EUR 650"])
    )

    # Unsupported & corrupt files
    (folder_root / "presentation.pptx").write_bytes(b"fake-pptx-content")
    (folder_root / "readme.txt").write_text("plain text readme", encoding="utf-8")
    (folder_root / "broken_fake.pdf").write_bytes(b"NOT A REAL PDF FILE")

    # Hidden / system files and hidden folder (must be skipped automatically)
    (folder_root / ".DS_Store").write_bytes(b"finder-metadata")
    (folder_root / "~$Claims_Draft_v1.docx").write_bytes(b"word-lock-file")
    (folder_root / ".hidden_secret.pdf").write_bytes(_make_native_pdf_bytes(["Should stay hidden"]))
    hidden_sub = folder_root / ".hidden_cache"
    hidden_sub.mkdir()
    (hidden_sub / "inside_hidden.pdf").write_bytes(_make_native_pdf_bytes(["Hidden nested"]))

    return {
        "family": family,
        "uspto_app": uspto_app,
        "existing_doc": existing_doc,
        "folder_root": folder_root,
    }


def test_folder_import_preview_nested_duplicates_unsupported_non_english_and_dates(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    vault_path: Path = isolated_env["vault_path"]

    fx = _create_fictional_import_fixture(isolated_env)
    family = fx["family"]
    uspto_app = fx["uspto_app"]
    existing_doc = fx["existing_doc"]
    folder_root: Path = fx["folder_root"]

    with SessionFactory() as db:
        docs_before = db.execute(select(Document)).scalars().all()
        apps_before = db.execute(select(PatentApplication)).scalars().all()
        backups_before = db.execute(select(BackupHistory)).scalars().all()
    vault_files_before = sorted(p for p in vault_path.rglob("*") if p.is_file())

    resp = client.post(
        "/api/documents/import/preview",
        json={"family_id": family["id"], "folder_path": str(folder_root)},
    )
    assert resp.status_code == 200, resp.text
    preview = resp.json()

    # Hidden/system files are omitted; all visible files are accounted for
    summary = preview["summary"]
    assert summary["skipped_hidden_count"] >= 4
    files_by_rel = {f["relative_path"]: f for f in preview["files"]}
    assert ".DS_Store" not in files_by_rel
    assert "~$Claims_Draft_v1.docx" not in files_by_rel
    assert ".hidden_secret.pdf" not in files_by_rel
    assert ".hidden_cache/inside_hidden.pdf" not in files_by_rel

    # Unsupported files listed cleanly as unsupported & unticked
    for unsup_rel in ("presentation.pptx", "readme.txt", "broken_fake.pdf"):
        assert files_by_rel[unsup_rel]["status"] == "unsupported"
        assert files_by_rel[unsup_rel]["include"] is False

    # Duplicates (both already-in-vault and intra-folder duplicate) shown but unticked
    vault_dup = files_by_rel["Already_In_Vault.pdf"]
    assert vault_dup["status"] == "duplicate"
    assert vault_dup["duplicate_scope"] == "vault"
    assert vault_dup["include"] is False
    assert vault_dup["duplicate_of_document_id"] == existing_doc["id"]

    intra_dup = files_by_rel["USPTO_18_900111/Billing/Attorney_Invoice_20260315_copy.pdf"]
    assert intra_dup["status"] == "duplicate"
    assert intra_dup["duplicate_scope"] == "within_import"
    assert intra_dup["include"] is False
    assert intra_dup["duplicate_of_relative_path"] == "USPTO_18_900111/Billing/Attorney_Invoice_20260315.pdf"

    # New supported PDF & .docx files are ticked by default
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["status"] == "new"
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["include"] is True
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["document_type"] == "Receipt"
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["document_date"] == "2026-01-15"
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["document_date_source"] == "filename"
    assert files_by_rel["2026-01-15_PCT_Filing_Receipt.pdf"]["link_mode"] == "family"

    # PDF metadata fallback date & Word metadata fallback date & blank date
    email_row = files_by_rel["Counsel_Email_Notes.pdf"]
    assert email_row["document_type"] == "Email"
    assert email_row["document_date"] == "2026-02-03"
    assert email_row["document_date_source"] == "pdf_metadata"

    core_docx_row = files_by_rel["CoreDate_Spec_Draft.docx"]
    assert core_docx_row["document_type"] == "Draft"
    assert core_docx_row["document_date"] == "2026-02-20"
    assert core_docx_row["document_date_source"] == "docx_metadata"

    undated_row = files_by_rel["Undated_General_Notes.pdf"]
    assert undated_row["document_date"] is None
    assert undated_row["document_date_source"] == "none"

    # Non-English filenames classified & dated properly
    vn_row = files_by_rel["VN_Đơn_quốc_gia/Bản_thảo_Đơn_sáng_chế_2026-05-12.docx"]
    assert vn_row["include"] is True
    assert vn_row["document_type"] == "Draft"
    assert vn_row["document_date"] == "2026-05-12"
    assert vn_row["subfolder_name"] == "VN_Đơn_quốc_gia"
    assert vn_row["link_mode"] == "subfolder"

    cn_row = files_by_rel["CN_国家阶段/审查意见_20260701.pdf"]
    assert cn_row["include"] is True
    assert cn_row["document_type"] == "Office Action"
    assert cn_row["document_date"] == "2026-07-01"
    assert cn_row["subfolder_name"] == "CN_国家阶段"

    de_row = files_by_rel["CN_国家阶段/DE_Übersetzung_Rechnung_2026-08-15.pdf"]
    assert de_row["document_type"] == "Invoice"
    assert de_row["document_date"] == "2026-08-15"

    # Every folder containing files at any depth gets its own mapping row, defaulting to nearest mapped parent
    nested_inv = files_by_rel["USPTO_18_900111/Billing/Attorney_Invoice_20260315.pdf"]
    assert nested_inv["subfolder_name"] == "USPTO_18_900111/Billing"
    assert nested_inv["document_type"] == "Invoice"
    assert nested_inv["document_date"] == "2026-03-15"
    assert nested_inv["link_mode"] == "subfolder"

    # Subfolder -> application guesses
    mappings_by_sub = {m["subfolder_name"]: m for m in preview["subfolder_mappings"]}
    assert mappings_by_sub["USPTO_18_900111"]["mode"] == "existing"
    assert mappings_by_sub["USPTO_18_900111"]["existing_application_id"] == uspto_app["id"]
    assert mappings_by_sub["USPTO_18_900111/Billing"]["mode"] == "same_as"
    assert mappings_by_sub["USPTO_18_900111/Billing"]["same_as_subfolder"] == "USPTO_18_900111"
    assert mappings_by_sub["EPO_National_Phase"]["mode"] == "create_new"
    assert mappings_by_sub["EPO_National_Phase"]["new_jurisdiction_code"] == "EPO"
    assert mappings_by_sub["EPO_National_Phase"]["new_application_type"] == "national_phase"
    assert mappings_by_sub["VN_Đơn_quốc_gia"]["mode"] == "create_new"
    assert mappings_by_sub["VN_Đơn_quốc_gia"]["new_jurisdiction_code"] == "IPVN"
    assert mappings_by_sub["CN_国家阶段"]["mode"] == "create_new"
    assert mappings_by_sub["CN_国家阶段"]["new_jurisdiction_code"] == "CNIPA"

    # Preview MUST write nothing to DB or Vault
    with SessionFactory() as db:
        assert len(db.execute(select(Document)).scalars().all()) == len(docs_before)
        assert len(db.execute(select(PatentApplication)).scalars().all()) == len(apps_before)
        assert len(db.execute(select(BackupHistory)).scalars().all()) == len(backups_before)
    assert sorted(p for p in vault_path.rglob("*") if p.is_file()) == vault_files_before


def test_editable_keyword_rules_in_settings(isolated_env):
    client = isolated_env["client"]
    tmp_path: Path = isolated_env["tmp_path"]

    fam = client.post(
        "/api/families",
        json={"internal_ref": "BIO-KW", "title": "Keyword Rules Test Family"},
    ).json()

    folder = tmp_path / "kw_test_folder"
    folder.mkdir()
    (folder / "2026-06-01_labmemo_sample.pdf").write_bytes(_make_native_pdf_bytes(["Lab memo text"]))

    initial_rules = client.get("/api/documents/import/keyword-rules").json()
    assert initial_rules["is_custom"] is False

    before_preview = client.post(
        "/api/documents/import/preview",
        json={"family_id": fam["id"], "folder_path": str(folder)},
    ).json()
    assert before_preview["files"][0]["document_type"] == "Other"

    updated_rules = list(initial_rules["rules"]) + [
        {"document_type": "Correspondence", "keywords": ["labmemo"]}
    ]
    put_resp = client.put("/api/documents/import/keyword-rules", json={"rules": updated_rules})
    assert put_resp.status_code == 200, put_resp.text
    assert put_resp.json()["is_custom"] is True

    after_preview = client.post(
        "/api/documents/import/preview",
        json={"family_id": fam["id"], "folder_path": str(folder)},
    ).json()
    assert after_preview["files"][0]["document_type"] == "Correspondence"
    assert after_preview["files"][0]["matched_keyword"] == "labmemo"

    reset_resp = client.post("/api/documents/import/keyword-rules/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["is_custom"] is False


def test_folder_import_commit_backup_first_preserve_originals_ocr_docx_and_no_auto_records(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    vault_path: Path = isolated_env["vault_path"]

    fx = _create_fictional_import_fixture(isolated_env)
    family = fx["family"]
    uspto_app = fx["uspto_app"]
    folder_root: Path = fx["folder_root"]

    # Record hashes and modification timestamps of every original source file
    source_stats_before = {}
    for p in folder_root.rglob("*"):
        if p.is_file():
            source_stats_before[p] = (
                hashlib.sha256(p.read_bytes()).hexdigest(),
                p.stat().st_mtime_ns,
            )

    with SessionFactory() as db:
        inv_before = len(db.execute(select(Invoice)).scalars().all())
        quote_before = len(db.execute(select(Quotation)).scalars().all())
        dl_before = len(db.execute(select(Deadline)).scalars().all())

    preview = client.post(
        "/api/documents/import/preview",
        json={"family_id": family["id"], "folder_path": str(folder_root)},
    ).json()

    # Simulate user editing preview before confirming:
    # - override Undated_General_Notes.pdf to Prior Art + enter a manual date + link directly to uspto_app
    # - untick CoreDate_Spec_Draft.docx
    commit_files = []
    for f in preview["files"]:
        row = dict(f)
        if row["relative_path"] == "Undated_General_Notes.pdf":
            row["document_type"] = "Prior Art"
            row["document_date"] = "2026-09-01"
            row["link_mode"] = "application"
            row["link_application_id"] = uspto_app["id"]
        elif row["relative_path"] == "CoreDate_Spec_Draft.docx":
            row["include"] = False
        commit_files.append(
            {
                "relative_path": row["relative_path"],
                "subfolder_name": row["subfolder_name"],
                "status": row["status"],
                "include": row["include"],
                "document_type": row["document_type"],
                "document_date": row["document_date"],
                "link_mode": row["link_mode"],
                "link_application_id": row["link_application_id"],
            }
        )

    commit_resp = client.post(
        "/api/documents/import/commit",
        json={
            "family_id": family["id"],
            "folder_path": str(folder_root),
            "subfolder_mappings": preview["subfolder_mappings"],
            "files": commit_files,
        },
    )
    assert commit_resp.status_code == 200, commit_resp.text
    report = commit_resp.json()

    assert report["no_financial_or_deadline_records_created"] is True
    assert report["backup"]["verification_status"] == "verified"
    backup_archive = Path(report["backup"]["archive_path"])
    assert backup_archive.exists()
    assert verify_backup_archive(str(backup_archive))["valid"] is True

    # Confirm backup ran BEFORE copying the new files into Vault
    with zipfile.ZipFile(backup_archive, "r") as zf:
        archived_members = set(zf.namelist())
    for imp in report["imported_documents"]:
        assert f"vault/{imp['vault_relative_path']}" not in archived_members

    counts = report["counts"]
    assert counts["created_applications_count"] == 3  # EPO, IPVN, CNIPA
    assert counts["pdf_imported_count"] == 9
    assert counts["docx_imported_count"] == 2
    assert counts["imported_count"] == 11
    assert counts["ocr_applied_count"] >= 1
    assert counts["skipped_duplicates"] == 2
    assert counts["skipped_unsupported"] == 3
    assert counts["skipped_excluded"] == 1

    # Verify newly created applications leave application_number & all dates blank
    created_by_sub = {a["subfolder_name"]: a for a in report["created_applications"]}
    assert set(created_by_sub.keys()) == {"EPO_National_Phase", "VN_Đơn_quốc_gia", "CN_国家阶段"}
    with SessionFactory() as db:
        for sub, created_info in created_by_sub.items():
            app_obj = db.get(PatentApplication, created_info["id"])
            assert app_obj is not None
            assert app_obj.application_number is None
            assert app_obj.filing_date is None
            assert app_obj.effective_priority_date is None

        # ZERO invoices, quotations, or deadlines created automatically
        assert len(db.execute(select(Invoice)).scalars().all()) == inv_before
        assert len(db.execute(select(Quotation)).scalars().all()) == quote_before
        assert len(db.execute(select(Deadline)).scalars().all()) == dl_before

        # Audit log records the batch import
        audit = (
            db.execute(select(AuditLog).where(AuditLog.action == "folder_import_completed"))
            .scalars()
            .first()
        )
        assert audit is not None
        audit_detail = json.loads(audit.detail_json or "{}")
        assert audit_detail["imported_document_count"] == 11
        assert audit_detail["ocr_applied_count"] >= 1

    # Every single original file in the source folder is untouched (exact SHA-256 & mtime)
    for orig_path, (orig_sha, orig_mtime) in source_stats_before.items():
        assert orig_path.exists()
        assert hashlib.sha256(orig_path.read_bytes()).hexdigest() == orig_sha
        assert orig_path.stat().st_mtime_ns == orig_mtime

    # Verify imported docs provenance, unchanged .docx SHA-256, FTS5 search, OCR & non-English download
    imported_by_name = {d["original_filename"]: d for d in report["imported_documents"]}

    claims_docx = imported_by_name["2026-02-10_Claims_Draft_v1.docx"]
    assert claims_docx["mime_type"] == DOCX_MIME_TYPE
    assert claims_docx["extraction_method"] == "docx_xml"
    assert claims_docx["original_source_path"] == str(folder_root / "2026-02-10_Claims_Draft_v1.docx")
    assert claims_docx["sha256_hash"] == hashlib.sha256(
        (folder_root / "2026-02-10_Claims_Draft_v1.docx").read_bytes()
    ).hexdigest()
    assert hashlib.sha256((vault_path / claims_docx["vault_relative_path"]).read_bytes()).hexdigest() == claims_docx["sha256_hash"]

    scanned_ep = imported_by_name["Scanned_EP_Notice.pdf"]
    assert scanned_ep["ocr_applied"] is True

    # Full-text search finds Word table cell, Vietnamese Word text, and scanned PDF OCR text
    assert any(d["id"] == claims_docx["id"] for d in client.get("/api/documents?q=K118R").json())
    assert any(d["id"] == claims_docx["id"] for d in client.get("/api/documents?q=thermostability").json())
    vn_docx = imported_by_name["Bản_thảo_Đơn_sáng_chế_2026-05-12.docx"]
    assert any(d["id"] == vn_docx["id"] for d in client.get("/api/documents?q=BioThao99").json())
    assert any(d["id"] == scanned_ep["id"] for d in client.get("/api/documents?q=EPO_OCR_TOKEN_774").json())

    # User-edited row overrides persisted cleanly
    edited_notes = imported_by_name["Undated_General_Notes.pdf"]
    assert edited_notes["document_type"] == "Prior Art"
    assert edited_notes["document_date"] == "2026-09-01"
    assert edited_notes["application_ids"] == [uspto_app["id"]]

    # Non-English PDF & .docx download via API without Latin-1 Content-Disposition errors
    for non_eng_name in (
        "审查意见_20260701.pdf",
        "Bản_thảo_Đơn_sáng_chế_2026-05-12.docx",
        "DE_Übersetzung_Rechnung_2026-08-15.pdf",
    ):
        d = imported_by_name[non_eng_name]
        dl = client.get(f"/api/documents/{d['id']}/file?download=1")
        assert dl.status_code == 200
        assert hashlib.sha256(dl.content).hexdigest() == d["sha256_hash"]
        assert "filename*=" in dl.headers.get("content-disposition", "")


def test_folder_import_aborts_cleanly_if_backup_fails(isolated_env):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    vault_path: Path = isolated_env["vault_path"]

    fx = _create_fictional_import_fixture(isolated_env, subfolder_name="BIO-ABORT")
    preview = client.post(
        "/api/documents/import/preview",
        json={"family_id": fx["family"]["id"], "folder_path": str(fx["folder_root"])},
    ).json()

    cfg = load_config()
    cfg.backup_dir = "/Volumes/NonExistent_External_Test_Drive/Patent_Backups"
    save_config(cfg)

    vault_before = sorted(p for p in vault_path.rglob("*") if p.is_file())
    with SessionFactory() as db:
        apps_before = len(db.execute(select(PatentApplication)).scalars().all())
        docs_before = len(db.execute(select(Document)).scalars().all())

    resp = client.post(
        "/api/documents/import/commit",
        json={
            "family_id": fx["family"]["id"],
            "folder_path": str(fx["folder_root"]),
            "subfolder_mappings": preview["subfolder_mappings"],
            "files": [
                {
                    "relative_path": f["relative_path"],
                    "subfolder_name": f["subfolder_name"],
                    "status": f["status"],
                    "include": f["include"],
                    "document_type": f["document_type"],
                    "document_date": f["document_date"],
                    "link_mode": f["link_mode"],
                    "link_application_id": f["link_application_id"],
                }
                for f in preview["files"]
            ],
        },
    )
    assert resp.status_code == 503
    assert sorted(p for p in vault_path.rglob("*") if p.is_file()) == vault_before
    with SessionFactory() as db:
        assert len(db.execute(select(PatentApplication)).scalars().all()) == apps_before
        assert len(db.execute(select(Document)).scalars().all()) == docs_before


def test_single_docx_upload_search_ocr_guard_and_open_in_word(isolated_env, monkeypatch: pytest.MonkeyPatch):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    fam = client.get("/api/families").json()[0]

    docx_bytes = _make_minimal_docx_bytes(
        [
            "Fictional Word Draft Agreement for Protease Assay",
            "UniqueSearchTerm_WordDraft_8821",
        ],
        table_rows=[["Jurisdiction", "Strategy"], ["EPO", "National Phase Entry"]],
    )

    up_resp = client.post(
        "/api/documents/upload",
        data={
            "title": "Fictional Protease Strategy Draft",
            "document_type": "Draft",
            "document_date": "2026-06-15",
            "family_ids_json": json.dumps([fam["id"]]),
        },
        files={"file": ("strategy_draft.docx", docx_bytes, DOCX_MIME_TYPE)},
    )
    assert up_resp.status_code == 201, up_resp.text
    doc = up_resp.json()["document"]
    assert doc["mime_type"] == DOCX_MIME_TYPE
    assert doc["extraction_method"] == "docx_xml"
    assert doc["sha256_hash"] == hashlib.sha256(docx_bytes).hexdigest()

    # Searchable in SQLite FTS5
    found = client.get("/api/documents?q=UniqueSearchTerm_WordDraft_8821").json()
    assert any(item["id"] == doc["id"] for item in found)

    # OCR and PDF page rendering return clear 400 on .docx
    assert client.post(f"/api/documents/{doc['id']}/ocr").status_code == 400
    assert client.get(f"/api/documents/{doc['id']}/pages/1").status_code == 400

    # Open in Word launches Microsoft Word and falls back to default app cleanly
    invoked_cmds: list[list[str]] = []

    def fake_word_success(cmd: list[str], **_kwargs):
        invoked_cmds.append(cmd)
        return types.SimpleNamespace(returncode=0, stderr="")

    with SessionFactory() as db:
        res_word = open_document_in_word(db, doc["id"], launcher=fake_word_success)
    assert res_word["opened"] is True
    assert res_word["opened_with"] == "Microsoft Word"
    assert invoked_cmds[0][:3] == ["/usr/bin/open", "-a", "Microsoft Word"]
    assert invoked_cmds[0][3].endswith(".docx")

    fallback_cmds: list[list[str]] = []

    def fake_word_fallback(cmd: list[str]):
        fallback_cmds.append(cmd)
        if "-a" in cmd:
            return types.SimpleNamespace(returncode=1, stderr="Unable to find application Microsoft Word")
        return types.SimpleNamespace(returncode=0, stderr="")

    with SessionFactory() as db:
        res_fb = open_document_in_word(db, doc["id"], launcher=fake_word_fallback)
    assert res_fb["opened"] is True
    assert res_fb["opened_with"] == "default_app"
    assert len(fallback_cmds) == 2
    assert fallback_cmds[1][0] == "/usr/bin/open"

    # API endpoint works end-to-end with mocked subprocess runner
    monkeypatch.setattr("app.services.document_service.subprocess.run", fake_word_success)
    api_open = client.post(f"/api/documents/{doc['id']}/open-in-word")
    assert api_open.status_code == 200, api_open.text
    assert api_open.json()["opened"] is True

    # PDF document rejects /open-in-word with 400
    pdf_doc = next(d for d in client.get("/api/documents").json() if d["mime_type"] == "application/pdf")
    assert client.post(f"/api/documents/{pdf_doc['id']}/open-in-word").status_code == 400

    # Unit check for native folder picker helper (selected vs cancelled)
    picked = pick_folder_dialog(runner=lambda _c: types.SimpleNamespace(returncode=0, stdout="/tmp/sample_fam/\n", stderr=""))
    assert picked == {"cancelled": False, "folder_path": "/tmp/sample_fam"}
    cancelled = pick_folder_dialog(runner=lambda _c: types.SimpleNamespace(returncode=1, stdout="", stderr="User canceled. (-128)"))
    assert cancelled == {"cancelled": True, "folder_path": None}


def test_schema_migrations_0005_to_0006_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "live_sim_0005.db"
    cfg_path = tmp_path / "config.json"
    vault_path = tmp_path / "Vault"
    backup_dir = tmp_path / "Backups"

    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("PPM_DB_PATH", str(db_path))
    monkeypatch.setenv("PPM_VAULT_PATH", str(vault_path))
    monkeypatch.setenv("PPM_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS", "1")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(alembic_cfg, "0005")
    with sqlite3.connect(str(db_path)) as conn:
        cols_before = {row[1] for row in conn.execute("PRAGMA table_info(documents)").fetchall()}
        assert "original_source_path" not in cols_before

    command.upgrade(alembic_cfg, "head")
    with sqlite3.connect(str(db_path)) as conn:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert ver == "0006"
        cols_after = {row[1] for row in conn.execute("PRAGMA table_info(documents)").fetchall()}
        assert "original_source_path" in cols_after
        assert [r[0] for r in conn.execute("PRAGMA integrity_check;").fetchall()] == ["ok"]
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
