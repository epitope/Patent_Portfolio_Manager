from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import HTTPException

from app.services.docx_service import extract_docx_core_date
from app.services.ocr_service import _run_local_vision_ocr_on_png, chunk_pages_text

XLSX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PNG_MIME_TYPE = "image/png"
JPEG_MIME_TYPE = "image/jpeg"

MAX_XLSX_XML_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MiB zip-bomb guard


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def validate_xlsx_bytes(file_bytes: bytes, filename: str) -> None:
    """Validate that uploaded or imported bytes represent a structurally valid OOXML .xlsx workbook."""
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded spreadsheet file is empty.")
    if not (filename or "").lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only valid Excel (.xlsx) files are accepted.")
    if not (file_bytes.startswith(b"PK\x03\x04") or file_bytes.startswith(b"PK\x05\x06")):
        raise HTTPException(
            status_code=400,
            detail="Only valid Excel (.xlsx) OOXML workbooks are accepted (invalid ZIP header).",
        )

    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
            names = zf.namelist()
            name_set = set(names)
            has_sheets = any(re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n, flags=re.IGNORECASE) for n in names)
            if "xl/workbook.xml" not in name_set and not has_sheets:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid Excel (.xlsx) archive: missing workbook/worksheet XML.",
                )
            total_xml_size = 0
            for info in zf.infolist():
                low = info.filename.lower()
                if (low.startswith("xl/") or low.startswith("docprops/")) and low.endswith(".xml"):
                    total_xml_size += info.file_size
                    if total_xml_size > MAX_XLSX_XML_UNCOMPRESSED_BYTES:
                        raise HTTPException(
                            status_code=400,
                            detail="Excel (.xlsx) XML payload exceeds the 50 MiB safety limit.",
                        )
    except HTTPException:
        raise
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid or corrupted Excel (.xlsx) file: {exc}",
        ) from exc


def extract_xlsx_core_date(file_path_or_bytes: Path | bytes) -> date | None:
    """Extract dcterms:created or dcterms:modified date from OOXML docProps/core.xml."""
    return extract_docx_core_date(file_path_or_bytes)


def _read_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    try:
        root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    except ET.ParseError:
        return []
    strings: list[str] = []
    for elem in root:
        if _local_name(elem.tag) != "si":
            continue
        parts = [node.text for node in elem.iter() if _local_name(node.tag) == "t" and node.text]
        strings.append("".join(parts))
    return strings


def _resolve_workbook_sheets(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Return ordered list of (sheet_name, archive_member_path)."""
    names = zf.namelist()
    name_set = set(names)
    rel_targets: dict[str, str] = {}

    if "xl/_rels/workbook.xml.rels" in name_set:
        try:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                if _local_name(rel.tag) != "Relationship":
                    continue
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target") or ""
                if not rid or not target:
                    continue
                clean = target.lstrip("/")
                if not clean.startswith("xl/"):
                    clean = f"xl/{clean}"
                rel_targets[rid] = clean
        except ET.ParseError:
            pass

    ordered: list[tuple[str, str]] = []
    if "xl/workbook.xml" in name_set:
        try:
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            for elem in wb_root.iter():
                if _local_name(elem.tag) != "sheet":
                    continue
                sheet_name = (elem.attrib.get("name") or "").strip()
                rid = None
                for k, v in elem.attrib.items():
                    if k == "r:id" or k.endswith("}id"):
                        rid = v
                        break
                target_path = rel_targets.get(rid or "")
                if target_path and target_path in name_set:
                    ordered.append((sheet_name or Path(target_path).stem, target_path))
        except ET.ParseError:
            pass

    if not ordered:
        sheet_files = sorted(n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n, flags=re.IGNORECASE))
        ordered = [(Path(sf).stem, sf) for sf in sheet_files]
    return ordered


def _extract_sheet_rows(xml_bytes: bytes, shared_strings: list[str]) -> list[str]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    rows_out: list[str] = []
    for row_elem in root.iter():
        if _local_name(row_elem.tag) != "row":
            continue
        row_cells: list[str] = []
        for cell in row_elem:
            if _local_name(cell.tag) != "c":
                continue
            ctype = cell.attrib.get("t", "")
            val = ""
            if ctype == "inlineStr":
                parts = [n.text for n in cell.iter() if _local_name(n.tag) == "t" and n.text]
                val = "".join(parts).strip()
            else:
                v_elem = next((n for n in cell if _local_name(n.tag) == "v"), None)
                raw_v = (v_elem.text or "").strip() if v_elem is not None else ""
                if ctype == "s" and raw_v.isdigit():
                    idx = int(raw_v)
                    if 0 <= idx < len(shared_strings):
                        val = shared_strings[idx].strip()
                else:
                    val = raw_v
            if val:
                row_cells.append(val)
        if row_cells:
            rows_out.append(" | ".join(row_cells))
    return rows_out


def extract_xlsx_text(xlsx_path: Path, exclude_from_ai_index: bool = False) -> dict[str, Any]:
    """Extract searchable sheet names and cell values locally from an Excel (.xlsx) workbook."""
    raw_bytes = xlsx_path.read_bytes()
    validate_xlsx_bytes(raw_bytes, xlsx_path.name)

    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        sheets = _resolve_workbook_sheets(zf)
        page_count = len(sheets) or None
        if exclude_from_ai_index:
            return {
                "page_count": page_count,
                "extraction_method": "skipped_ai_excluded",
                "ocr_applied": False,
                "extracted_text": "",
                "text_extraction_status": "excluded",
                "chunks": [],
                "ocr_avg_confidence": None,
            }

        shared_strings = _read_shared_strings(zf)
        sheet_sections: list[tuple[int, str]] = []
        for idx, (sheet_name, member_path) in enumerate(sheets, start=1):
            rows = _extract_sheet_rows(zf.read(member_path), shared_strings)
            if rows:
                section_text = f"=== Sheet: {sheet_name} ===\n" + "\n".join(rows)
                sheet_sections.append((idx, section_text))

    combined_text = "\n\n".join(sec for _, sec in sheet_sections)
    chunks = chunk_pages_text(sheet_sections) if combined_text.strip() else []
    return {
        "page_count": page_count,
        "extraction_method": "xlsx_xml",
        "ocr_applied": False,
        "extracted_text": combined_text,
        "text_extraction_status": "completed",
        "chunks": chunks,
        "ocr_avg_confidence": None,
    }


def validate_image_bytes(file_bytes: bytes, filename: str) -> tuple[str, str]:
    """Validate that uploaded or imported bytes are a valid PNG or JPEG image."""
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded image file is empty.")
    ext = Path(filename or "").suffix.lower()
    if ext == ".png":
        if not file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(status_code=400, detail="Invalid PNG file (bad PNG header).")
        mime_type = PNG_MIME_TYPE
    elif ext in (".jpg", ".jpeg"):
        if not file_bytes.startswith(b"\xff\xd8\xff"):
            raise HTTPException(status_code=400, detail="Invalid JPEG image (bad JPEG header).")
        mime_type = JPEG_MIME_TYPE
    else:
        raise HTTPException(status_code=400, detail="Only PNG (.png) and JPEG (.jpg/.jpeg) images are accepted.")

    try:
        pix = pymupdf.Pixmap(file_bytes)
        if pix.width <= 0 or pix.height <= 0:
            raise ValueError("Image has zero width or height")
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid or corrupted image file ({ext}): {exc}",
        ) from exc

    return ext, mime_type


def extract_image_text(image_path: Path, exclude_from_ai_index: bool = False) -> dict[str, Any]:
    """Run local Apple Vision OCR on a PNG/JPEG image; stores safely even if image contains no text."""
    if exclude_from_ai_index:
        return {
            "page_count": 1,
            "extraction_method": "skipped_ai_excluded",
            "ocr_applied": False,
            "extracted_text": "",
            "text_extraction_status": "excluded",
            "chunks": [],
            "ocr_avg_confidence": None,
        }

    ocr_text = ""
    avg_conf: float | None = None
    try:
        raw_text, conf = _run_local_vision_ocr_on_png(image_path)
        ocr_text = (raw_text or "").strip()
        if ocr_text:
            avg_conf = round(conf, 3)
    except Exception:
        ocr_text = ""

    if ocr_text:
        return {
            "page_count": 1,
            "extraction_method": "vision_ocr_image",
            "ocr_applied": True,
            "extracted_text": ocr_text,
            "text_extraction_status": "completed",
            "chunks": chunk_pages_text([(1, ocr_text)]),
            "ocr_avg_confidence": avg_conf,
        }

    return {
        "page_count": 1,
        "extraction_method": "image_stored",
        "ocr_applied": False,
        "extracted_text": "",
        "text_extraction_status": "completed",
        "chunks": [],
        "ocr_avg_confidence": None,
    }
