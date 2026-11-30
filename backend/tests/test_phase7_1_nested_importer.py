from __future__ import annotations

import hashlib
import io
import json
import types
import xml.sax.saxutils as xml_escape
import zipfile
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import select

from app.models.deadlines import Deadline
from app.models.documents_system import AuditLog, BackupHistory, Document
from app.models.financials import Invoice, Quotation
from app.models.portfolio import PatentApplication
from app.services.backup_service import verify_backup_archive
from app.services.spreadsheet_image_service import JPEG_MIME_TYPE, PNG_MIME_TYPE, XLSX_MIME_TYPE
from tests.test_phase7_folder_import_and_docx import (
    _make_minimal_docx_bytes,
    _make_native_pdf_bytes,
)


def _make_minimal_xlsx_bytes(sheets: dict[str, list[list[str | int | float]]]) -> bytes:
    content_types_overrides = [
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>',
    ]
    shared_strings: list[str] = []
    shared_idx: dict[str, int] = {}

    def get_shared_id(val: str) -> int:
        if val not in shared_idx:
            shared_idx[val] = len(shared_strings)
            shared_strings.append(val)
        return shared_idx[val]

    sheet_entries: list[tuple[int, str, str, str]] = []
    for idx, (sheet_name, rows) in enumerate(sheets.items(), start=1):
        target = f"worksheets/sheet{idx}.xml"
        rid = f"rId{idx}"
        content_types_overrides.append(
            f'<Override PartName="/xl/{target}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        rows_xml: list[str] = []
        for r_i, row in enumerate(rows, start=1):
            cells_xml: list[str] = []
            for c_i, cell in enumerate(row):
                col_letter = chr(ord("A") + c_i)
                ref = f"{col_letter}{r_i}"
                if isinstance(cell, (int, float)):
                    cells_xml.append(f'<c r="{ref}"><v>{cell}</v></c>')
                else:
                    s_id = get_shared_id(str(cell))
                    cells_xml.append(f'<c r="{ref}" t="s"><v>{s_id}</v></c>')
            rows_xml.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(rows_xml)}</sheetData>'
            "</worksheet>"
        )
        sheet_entries.append((idx, sheet_name, target, sheet_xml))

    si_xml = "".join(f"<si><t>{xml_escape.escape(s)}</t></si>" for s in shared_strings)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">'
        f"{si_xml}</sst>"
    )
    wb_sheets_xml = "".join(
        f'<sheet name="{xml_escape.escape(name)}" sheetId="{idx}" r:id="rId{idx}"/>'
        for idx, name, _target, _xml in sheet_entries
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{wb_sheets_xml}</sheets>"
        "</workbook>"
    )
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="{target}"/>'
            for idx, _name, target, _xml in sheet_entries
        )
        + "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-officedocument.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'{"".join(content_types_overrides)}'
        "</Types>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        for _idx, _name, target, sheet_xml in sheet_entries:
            zf.writestr(f"xl/{target}", sheet_xml)
    return buf.getvalue()


def _make_text_image_bytes(lines: list[str], fmt: str = "png") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=900, height=500)
    for idx, line in enumerate(lines):
        page.insert_text((50, 100 + idx * 55), line, fontsize=28, color=(0, 0, 0))
    pix = page.get_pixmap(dpi=150)
    data = pix.tobytes(fmt)
    doc.close()
    return data


def _build_nested_family_tree_fixture(tmp_path: Path) -> Path:
    root = tmp_path / "BIO-NESTED_Fictional_Family"
    root.mkdir(parents=True)

    # Top-level whole-family folders
    (root / "0_strategy notes").mkdir()
    (root / "0_strategy notes" / "strategy_roadmap_2025-01-10.pdf").write_bytes(
        _make_native_pdf_bytes(["Fictional Filing Strategy BIO-NESTED"])
    )

    (root / "1_draft versions").mkdir()
    (root / "1_draft versions" / "specification_draft_v1_2025-02-01.docx").write_bytes(
        _make_minimal_docx_bytes(["Draft patent claims for Fictional Lipase Variant L-55."])
    )

    (root / "2_images").mkdir()
    (root / "2_images" / "fig1_crystal_diagram.png").write_bytes(
        _make_text_image_bytes(["FIGURE 1", "CRYSTAL_MAP_L55"], fmt="png")
    )
    (root / "2_images" / "gel_assay_photo.jpg").write_bytes(
        _make_text_image_bytes(["SDS PAGE GEL SAMPLE"], fmt="jpg")
    )

    # First filing in named country ("prior to PCT")
    (root / "3_Singapore patent prior to PCT").mkdir()
    (root / "3_Singapore patent prior to PCT" / "SG_Filing_Receipt_2025-03-01.pdf").write_bytes(
        _make_native_pdf_bytes(["IPOS SINGAPORE PRIORITY FILING RECEIPT"])
    )

    # Main PCT application + two secondary PCT folders sharing an in-import duplicate
    pct_req_bytes = _make_native_pdf_bytes(["WIPO PCT REQUEST FORM PCT/XX2026/000099"])
    (root / "4_PCT application").mkdir()
    (root / "4_PCT application" / "PCT_Request_2026-02-20.pdf").write_bytes(pct_req_bytes)

    (root / "5_PCT publication").mkdir()
    (root / "5_PCT publication" / "WO2026000099_Publication_2026-09-03.pdf").write_bytes(
        _make_native_pdf_bytes(["WIPO PCT PUBLICATION WO 2026/000099"])
    )

    (root / "5.1_PCT submission at receiving office").mkdir()
    (root / "5.1_PCT submission at receiving office" / "RO_Transmittal_2026-02-21.pdf").write_bytes(
        _make_native_pdf_bytes(["RECEIVING OFFICE TRANSMITTAL FORM"])
    )
    # Exact SHA-256 duplicate of 4_PCT application/PCT_Request_2026-02-20.pdf inside the same import!
    (root / "5.1_PCT submission at receiving office" / "PCT_Request_copy_in_RO.pdf").write_bytes(pct_req_bytes)

    # Container national-phase folder holding loose family files + country apps + IPRP + name change
    nat_root = root / "6_National phase after PCT"
    nat_root.mkdir()
    (nat_root / "cost estimates.pdf").write_bytes(
        _make_native_pdf_bytes(["Fictional multi-country national phase cost estimate PDF"])
    )
    (nat_root / "cost estimates.xlsx").write_bytes(
        _make_minimal_xlsx_bytes(
            {
                "NationalPhaseBudget": [
                    ["Jurisdiction", "Stage", "EstimateUSD"],
                    ["EPO", "Entry", 4200],
                    ["CNIPA", "Translation_XLSX_TOKEN_901", 3100],
                ]
            }
        )
    )
    (nat_root / "screenshot.png").write_bytes(
        _make_text_image_bytes(["PORTAL STATUS SCREEN", "SCREENSHOT_TOKEN_642"], fmt="png")
    )

    # Four national-phase folders + deeply nested subfolder under EPO
    (nat_root / "EPO" / "Billing").mkdir(parents=True)
    (nat_root / "EPO" / "EP_Entry_Receipt_2027-08-15.pdf").write_bytes(
        _make_native_pdf_bytes(["EPO REGIONAL PHASE ENTRY RECEIPT"])
    )
    (nat_root / "EPO" / "Billing" / "EP_Entry_Invoice_2027-08-20.pdf").write_bytes(
        _make_native_pdf_bytes(["EPO REGIONAL PHASE INVOICE NO AUTO ENTRY"])
    )

    (nat_root / "Chinese IPO").mkdir()
    (nat_root / "Chinese IPO" / "CN_First_Office_Action_2027-09-10.pdf").write_bytes(
        _make_native_pdf_bytes(["CNIPA NATIONAL PHASE FIRST ACTION"])
    )

    (nat_root / "USPTO").mkdir()
    (nat_root / "USPTO" / "US_Notice_Missing_Parts_2027-09-20.pdf").write_bytes(
        _make_native_pdf_bytes(["USPTO 371 NATIONAL STAGE NOTICE"])
    )

    (nat_root / "Indian IPO").mkdir()
    (nat_root / "Indian IPO" / "IN_FER_Examination_2027-10-05.pdf").write_bytes(
        _make_native_pdf_bytes(["INDIAN PATENT OFFICE FIRST EXAMINATION REPORT"])
    )

    (nat_root / "International Preliminary Report on Patentability").mkdir()
    (
        nat_root
        / "International Preliminary Report on Patentability"
        / "IPRP_ChapterII_2027-06-01.pdf"
    ).write_bytes(_make_native_pdf_bytes(["IPRP CHAPTER II REPORT"]))

    (nat_root / "Company name change request").mkdir()
    (nat_root / "Company name change request" / "Name_Change_Request_2027-07-01.pdf").write_bytes(
        _make_native_pdf_bytes(["APPLICANT CORPORATE NAME CHANGE REQUEST"])
    )

    (root / "7_Deed of assignment").mkdir()
    (root / "7_Deed of assignment" / "Signed_Deed_of_Assignment_2025-02-15.pdf").write_bytes(
        _make_native_pdf_bytes(["EXECUTED ASSIGNMENT TO SAMPLE BIOLABS INC."])
    )

    (root / "8_Scratch_To_Exclude").mkdir()
    (root / "8_Scratch_To_Exclude" / "old_scratch_notes.pdf").write_bytes(
        _make_native_pdf_bytes(["Excluded folder scratch note that must never be imported"])
    )

    return root


def test_nested_family_pattern_end_to_end(isolated_env, monkeypatch: pytest.MonkeyPatch):
    client = isolated_env["client"]
    SessionFactory = isolated_env["SessionFactory"]
    vault_path: Path = isolated_env["vault_path"]
    tmp_path: Path = isolated_env["tmp_path"]

    fam = client.post(
        "/api/families",
        json={
            "internal_ref": "BIO-NESTED",
            "title": "Fictional Lipase Variants Nested Import",
            "short_name": "Lipase-L55",
            "technology_area": "Industrial Biotechnology",
        },
    ).json()

    folder_root = _build_nested_family_tree_fixture(tmp_path)

    with SessionFactory() as db:
        inv_before = len(db.execute(select(Invoice)).scalars().all())
        quote_before = len(db.execute(select(Quotation)).scalars().all())
        dl_before = len(db.execute(select(Deadline)).scalars().all())
        apps_before = len(db.execute(select(PatentApplication)).scalars().all())
        docs_before = len(db.execute(select(Document)).scalars().all())
        backups_before = len(db.execute(select(BackupHistory)).scalars().all())

    # 1. Read-only preview scan
    prev_resp = client.post(
        "/api/documents/import/preview",
        json={"family_id": fam["id"], "folder_path": str(folder_root)},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    preview = prev_resp.json()

    # In-import duplicate flagged explicitly on both duplicate & original copy
    assert preview["summary"]["in_import_duplicate_count"] == 1
    assert preview["summary"]["unsupported_count"] == 0  # .xlsx, .png, .jpg all accepted!

    files_by_rel = {f["relative_path"]: f for f in preview["files"]}
    orig_pct = files_by_rel["4_PCT application/PCT_Request_2026-02-20.pdf"]
    dup_pct = files_by_rel["5.1_PCT submission at receiving office/PCT_Request_copy_in_RO.pdf"]
    assert orig_pct["include"] is True
    assert orig_pct["in_import_duplicate_paths"] == [
        "5.1_PCT submission at receiving office/PCT_Request_copy_in_RO.pdf"
    ]
    assert dup_pct["status"] == "duplicate"
    assert dup_pct["duplicate_scope"] == "within_import"
    assert dup_pct["duplicate_of_relative_path"] == "4_PCT application/PCT_Request_2026-02-20.pdf"
    assert dup_pct["include"] is False

    # .xlsx, .png, .jpg are accepted & ticked
    for ext_rel in (
        "6_National phase after PCT/cost estimates.xlsx",
        "6_National phase after PCT/screenshot.png",
        "2_images/fig1_crystal_diagram.png",
        "2_images/gel_assay_photo.jpg",
    ):
        assert files_by_rel[ext_rel]["status"] == "new"
        assert files_by_rel[ext_rel]["include"] is True

    # Check every nested folder has its own mapping row and exact Phase 7.1 heuristic guesses
    maps = {m["subfolder_name"]: m for m in preview["subfolder_mappings"]}
    assert maps["0_strategy notes"]["mode"] == "family"
    assert maps["1_draft versions"]["mode"] == "family"
    assert maps["2_images"]["mode"] == "family"
    assert maps["7_Deed of assignment"]["mode"] == "family"
    assert maps["6_National phase after PCT"]["mode"] == "family"
    assert maps["6_National phase after PCT/Company name change request"]["mode"] == "family"

    # First filing in named country (never WIPO/PCT) + requires type confirmation
    sg_map = maps["3_Singapore patent prior to PCT"]
    assert sg_map["mode"] == "create_new"
    assert sg_map["new_jurisdiction_code"] == "IPOS"
    assert sg_map["new_application_type"] is None
    assert sg_map["requires_type_confirmation"] is True
    assert sg_map["type_confirmed"] is False

    # Main PCT + three 'same_as' folders pointing to it (including IPRP under 6_National phase)
    assert maps["4_PCT application"]["mode"] == "create_new"
    assert maps["4_PCT application"]["new_jurisdiction_code"] == "WIPO"
    assert maps["4_PCT application"]["new_application_type"] == "pct"
    for sec_pct in (
        "5_PCT publication",
        "5.1_PCT submission at receiving office",
        "6_National phase after PCT/International Preliminary Report on Patentability",
    ):
        assert maps[sec_pct]["mode"] == "same_as"
        assert maps[sec_pct]["same_as_subfolder"] == "4_PCT application"

    # Four national phase applications + nested EPO/Billing inheriting parent EPO
    assert maps["6_National phase after PCT/EPO"]["mode"] == "create_new"
    assert maps["6_National phase after PCT/EPO"]["new_jurisdiction_code"] == "EPO"
    assert maps["6_National phase after PCT/EPO"]["new_application_type"] == "national_phase"
    assert maps["6_National phase after PCT/EPO/Billing"]["mode"] == "same_as"
    assert maps["6_National phase after PCT/EPO/Billing"]["same_as_subfolder"] == "6_National phase after PCT/EPO"
    assert maps["6_National phase after PCT/Chinese IPO"]["new_jurisdiction_code"] == "CNIPA"
    assert maps["6_National phase after PCT/USPTO"]["new_jurisdiction_code"] == "USPTO"
    assert maps["6_National phase after PCT/Indian IPO"]["new_jurisdiction_code"] == "IPIN"

    # Helper to build commit payload cleanly
    def build_commit_payload(override_maps=None, override_files=None):
        m_list = [dict(m) for m in (override_maps if override_maps is not None else preview["subfolder_mappings"])]
        f_list = [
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
            for f in (override_files if override_files is not None else preview["files"])
        ]
        return {
            "family_id": fam["id"],
            "folder_path": str(folder_root),
            "subfolder_mappings": m_list,
            "files": f_list,
        }

    # 2. Attempting to commit WITHOUT confirming first-filing type fails 400 and mutates nothing
    unconfirmed_maps = []
    for m in preview["subfolder_mappings"]:
        row = dict(m)
        if row["subfolder_name"] == "8_Scratch_To_Exclude":
            row["mode"] = "excluded"
        unconfirmed_maps.append(row)

    bad_unconfirmed = client.post("/api/documents/import/commit", json=build_commit_payload(unconfirmed_maps))
    assert bad_unconfirmed.status_code == 400
    assert "confirm" in bad_unconfirmed.text.lower()
    with SessionFactory() as db:
        assert len(db.execute(select(BackupHistory)).scalars().all()) == backups_before
        assert len(db.execute(select(PatentApplication)).scalars().all()) == apps_before
        assert len(db.execute(select(Document)).scalars().all()) == docs_before

    # 3. Circular or excluded 'same_as' target also rejected cleanly with 400
    bad_excluded_ref = []
    for m in unconfirmed_maps:
        row = dict(m)
        if row["subfolder_name"] == "3_Singapore patent prior to PCT":
            row["new_application_type"] = "direct_non_provisional"
            row["type_confirmed"] = True
        elif row["subfolder_name"] == "5_PCT publication":
            row["mode"] = "same_as"
            row["same_as_subfolder"] = "8_Scratch_To_Exclude"
        bad_excluded_ref.append(row)
    assert client.post("/api/documents/import/commit", json=build_commit_payload(bad_excluded_ref)).status_code == 400

    bad_cycle = []
    for m in unconfirmed_maps:
        row = dict(m)
        if row["subfolder_name"] == "3_Singapore patent prior to PCT":
            row["new_application_type"] = "direct_non_provisional"
            row["type_confirmed"] = True
        elif row["subfolder_name"] == "5_PCT publication":
            row["mode"] = "same_as"
            row["same_as_subfolder"] = "5.1_PCT submission at receiving office"
        elif row["subfolder_name"] == "5.1_PCT submission at receiving office":
            row["mode"] = "same_as"
            row["same_as_subfolder"] = "5_PCT publication"
        bad_cycle.append(row)
    assert client.post("/api/documents/import/commit", json=build_commit_payload(bad_cycle)).status_code == 400

    # 4. Valid end-to-end commit: confirm IPOS first-filing type + exclude 8_Scratch_To_Exclude
    valid_maps = []
    for m in preview["subfolder_mappings"]:
        row = dict(m)
        if row["subfolder_name"] == "3_Singapore patent prior to PCT":
            row["new_application_type"] = "direct_non_provisional"
            row["type_confirmed"] = True
        elif row["subfolder_name"] == "8_Scratch_To_Exclude":
            row["mode"] = "excluded"
        valid_maps.append(row)

    commit_resp = client.post("/api/documents/import/commit", json=build_commit_payload(valid_maps))
    assert commit_resp.status_code == 200, commit_resp.text
    report = commit_resp.json()

    # Exact applications created: 1 first filing (IPOS), 1 PCT (WIPO), 4 national phase (EPO, CNIPA, USPTO, IPIN)
    created_apps = report["created_applications"]
    assert len(created_apps) == 6
    created_by_jur = [(a["jurisdiction_code"], a["application_type"]) for a in created_apps]
    assert sorted(created_by_jur) == sorted(
        [
            ("IPOS", "direct_non_provisional"),
            ("WIPO", "pct"),
            ("EPO", "national_phase"),
            ("CNIPA", "national_phase"),
            ("USPTO", "national_phase"),
            ("IPIN", "national_phase"),
        ]
    )

    app_id_by_jur = {a["jurisdiction_code"]: a["id"] for a in created_apps}

    # Counts match exact non-duplicate non-excluded files (19 imported: 14 PDF, 1 DOCX, 1 XLSX, 3 PNG/JPG)
    counts = report["counts"]
    assert counts["created_applications_count"] == 6
    assert counts["pdf_imported_count"] == 14
    assert counts["docx_imported_count"] == 1
    assert counts["xlsx_imported_count"] == 1
    assert counts["image_imported_count"] == 3
    assert counts["imported_count"] == 19
    assert counts["skipped_duplicates"] == 1
    assert counts["skipped_excluded"] == 1
    assert report["no_financial_or_deadline_records_created"] is True

    # Verify every single file linked correctly and nothing from excluded folder entered Vault/DB
    imported_by_name = {d["original_filename"]: d for d in report["imported_documents"]}
    assert "old_scratch_notes.pdf" not in imported_by_name
    assert "PCT_Request_copy_in_RO.pdf" not in imported_by_name

    # Whole family folders + container loose files -> linked to family only
    for fam_file in (
        "strategy_roadmap_2025-01-10.pdf",
        "specification_draft_v1_2025-02-01.docx",
        "fig1_crystal_diagram.png",
        "gel_assay_photo.jpg",
        "cost estimates.pdf",
        "cost estimates.xlsx",
        "screenshot.png",
        "Name_Change_Request_2027-07-01.pdf",
        "Signed_Deed_of_Assignment_2025-02-15.pdf",
    ):
        assert imported_by_name[fam_file]["family_ids"] == [fam["id"]]
        assert imported_by_name[fam_file]["application_ids"] == []

    # First filing linked to IPOS
    assert imported_by_name["SG_Filing_Receipt_2025-03-01.pdf"]["application_ids"] == [app_id_by_jur["IPOS"]]

    # All 4 PCT folders -> linked to the ONE WIPO PCT app
    for pct_file in (
        "PCT_Request_2026-02-20.pdf",
        "WO2026000099_Publication_2026-09-03.pdf",
        "RO_Transmittal_2026-02-21.pdf",
        "IPRP_ChapterII_2027-06-01.pdf",
    ):
        assert imported_by_name[pct_file]["application_ids"] == [app_id_by_jur["WIPO"]]

    # Four national-phase folders + nested EPO/Billing -> linked to respective national-phase apps
    assert imported_by_name["EP_Entry_Receipt_2027-08-15.pdf"]["application_ids"] == [app_id_by_jur["EPO"]]
    assert imported_by_name["EP_Entry_Invoice_2027-08-20.pdf"]["application_ids"] == [app_id_by_jur["EPO"]]
    assert imported_by_name["CN_First_Office_Action_2027-09-10.pdf"]["application_ids"] == [app_id_by_jur["CNIPA"]]
    assert imported_by_name["US_Notice_Missing_Parts_2027-09-20.pdf"]["application_ids"] == [app_id_by_jur["USPTO"]]
    assert imported_by_name["IN_FER_Examination_2027-10-05.pdf"]["application_ids"] == [app_id_by_jur["IPIN"]]

    # .xlsx stored unchanged and searchable via FTS5
    xlsx_doc = imported_by_name["cost estimates.xlsx"]
    assert xlsx_doc["mime_type"] == XLSX_MIME_TYPE
    assert xlsx_doc["extraction_method"] == "xlsx_xml"
    assert xlsx_doc["sha256_hash"] == hashlib.sha256(
        (folder_root / "6_National phase after PCT" / "cost estimates.xlsx").read_bytes()
    ).hexdigest()
    assert any(d["id"] == xlsx_doc["id"] for d in client.get("/api/documents?q=Translation_XLSX_TOKEN_901").json())

    # .png OCR-indexed & searchable, and .png/.jpg stream inline cleanly
    png_doc = imported_by_name["screenshot.png"]
    assert png_doc["mime_type"] == PNG_MIME_TYPE
    assert png_doc["ocr_applied"] is True
    assert any(d["id"] == png_doc["id"] for d in client.get("/api/documents?q=SCREENSHOT_TOKEN_642").json())
    png_stream = client.get(f"/api/documents/{png_doc['id']}/file")
    assert png_stream.status_code == 200
    assert png_stream.headers["content-disposition"].startswith("inline;")

    jpg_doc = imported_by_name["gel_assay_photo.jpg"]
    assert jpg_doc["mime_type"] == JPEG_MIME_TYPE
    assert hashlib.sha256((vault_path / jpg_doc["vault_relative_path"]).read_bytes()).hexdigest() == jpg_doc["sha256_hash"]
    assert client.get(f"/api/documents/{jpg_doc['id']}/file").status_code == 200

    # open-external endpoint launches Excel for .xlsx (mocked)
    opened_cmds: list[list[str]] = []

    def fake_open(cmd: list[str], **_kw):
        opened_cmds.append(cmd)
        return types.SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr("app.services.document_service.subprocess.run", fake_open)
    ext_resp = client.post(f"/api/documents/{xlsx_doc['id']}/open-external")
    assert ext_resp.status_code == 200, ext_resp.text
    assert ext_resp.json()["opened_with"] == "Microsoft Excel"
    assert opened_cmds[0][:3] == ["/usr/bin/open", "-a", "Microsoft Excel"]

    # Pre-import verified backup valid; zero invoices/quotes/deadlines auto-created
    assert verify_backup_archive(report["backup"]["archive_path"])["valid"] is True
    with SessionFactory() as db:
        assert len(db.execute(select(Invoice)).scalars().all()) == inv_before
        assert len(db.execute(select(Quotation)).scalars().all()) == quote_before
        assert len(db.execute(select(Deadline)).scalars().all()) == dl_before
        assert db.execute(select(AuditLog).where(AuditLog.action == "folder_import_completed")).scalars().first() is not None

    # Confirm the IPOS first filing type drives the 12-month priority deadline once filing_date is filled
    patch_ipos = client.patch(
        f"/api/applications/{app_id_by_jur['IPOS']}",
        json={"application_number": "00000000099X", "filing_date": "2025-03-01"},
    )
    assert patch_ipos.status_code == 200
    cand = client.post(f"/api/applications/{app_id_by_jur['IPOS']}/deadlines/preview-rules").json()
    assert any(c["rule_code"] == "PARIS_PRIORITY_12M" and c["due_date"] == "2026-03-01" for c in cand)
