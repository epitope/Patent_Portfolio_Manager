from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from app.services.ocr_service import chunk_pages_text

DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

MAX_DOCX_XML_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MiB zip-bomb guard

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_DC_TERMS_NS = "http://purl.org/dc/terms/"


def _w_tag(local: str) -> str:
    return f"{{{_W_NS}}}{local}"


def validate_docx_bytes(file_bytes: bytes, filename: str) -> None:
    """Validate that uploaded or imported bytes represent a structurally valid OOXML .docx archive."""
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded Word file is empty.")
    if not filename.lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Only valid Word (.docx) files are accepted.")
    if not (file_bytes.startswith(b"PK\x03\x04") or file_bytes.startswith(b"PK\x05\x06")):
        raise HTTPException(
            status_code=400,
            detail="Only valid Word (.docx) OOXML documents are accepted (invalid ZIP header).",
        )

    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid Word (.docx) archive: missing required 'word/document.xml'.",
                )
            total_xml_size = 0
            for info in zf.infolist():
                low_name = info.filename.lower()
                if (low_name.startswith("word/") or low_name.startswith("docprops/")) and low_name.endswith(".xml"):
                    total_xml_size += info.file_size
                    if total_xml_size > MAX_DOCX_XML_UNCOMPRESSED_BYTES:
                        raise HTTPException(
                            status_code=400,
                            detail="Word (.docx) XML payload exceeds the 50 MiB safety limit.",
                        )
    except HTTPException:
        raise
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid or corrupted Word (.docx) file: {exc}",
        ) from exc


def extract_docx_core_date(file_path_or_bytes: Path | bytes) -> date | None:
    """Extract dcterms:created or dcterms:modified date from docProps/core.xml when present."""
    try:
        zf_ctx = (
            zipfile.ZipFile(io.BytesIO(file_path_or_bytes), "r")
            if isinstance(file_path_or_bytes, (bytes, bytearray))
            else zipfile.ZipFile(file_path_or_bytes, "r")
        )
        with zf_ctx as zf:
            if "docProps/core.xml" not in zf.namelist():
                return None
            info = zf.getinfo("docProps/core.xml")
            if info.file_size > 2 * 1024 * 1024:
                return None
            core_xml = zf.read("docProps/core.xml")
        root = ET.fromstring(core_xml)
        for tag in (f"{{{_DC_TERMS_NS}}}created", f"{{{_DC_TERMS_NS}}}modified"):
            elem = root.find(tag)
            if elem is not None and elem.text:
                m = re.match(r"^\s*((?:19|20)\d{2})-(\d{2})-(\d{2})", elem.text.strip())
                if m:
                    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    if 1980 <= y <= 2099:
                        return date(y, mo, d)
    except Exception:
        return None
    return None


def _extract_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    t_tag = _w_tag("t")
    tab_tag = _w_tag("tab")
    br_tag = _w_tag("br")
    cr_tag = _w_tag("cr")
    for node in p_elem.iter():
        if node.tag == t_tag and node.text:
            parts.append(node.text)
        elif node.tag == tab_tag:
            parts.append("\t")
        elif node.tag in (br_tag, cr_tag):
            parts.append("\n")
    return "".join(parts).strip()


def _extract_table_lines(tbl_elem: ET.Element) -> list[str]:
    lines: list[str] = []
    tr_tag = _w_tag("tr")
    tc_tag = _w_tag("tc")
    p_tag = _w_tag("p")
    for row in tbl_elem.findall(tr_tag):
        cells_text: list[str] = []
        for cell in row.findall(tc_tag):
            cell_paras = [_extract_paragraph_text(p) for p in cell.findall(f".//{p_tag}")]
            joined = " ".join(txt for txt in cell_paras if txt)
            cells_text.append(joined)
        row_line = " | ".join(cells_text).strip(" |")
        if row_line:
            lines.append(row_line)
    return lines


def _extract_blocks_from_container(container: ET.Element, out: list[str]) -> None:
    p_tag = _w_tag("p")
    tbl_tag = _w_tag("tbl")
    for child in container:
        if child.tag == p_tag:
            txt = _extract_paragraph_text(child)
            if txt:
                out.append(txt)
        elif child.tag == tbl_tag:
            out.extend(_extract_table_lines(child))
        else:
            _extract_blocks_from_container(child, out)


def _extract_xml_text(xml_bytes: bytes) -> list[str]:
    root = ET.fromstring(xml_bytes)
    body = root.find(_w_tag("body"))
    container = body if body is not None else root
    blocks: list[str] = []
    _extract_blocks_from_container(container, blocks)
    return blocks


def _read_app_page_count(zf: zipfile.ZipFile) -> int | None:
    try:
        if "docProps/app.xml" not in zf.namelist():
            return None
        info = zf.getinfo("docProps/app.xml")
        if info.file_size > 2 * 1024 * 1024:
            return None
        root = ET.fromstring(zf.read("docProps/app.xml"))
        for elem in root.iter():
            if elem.tag.endswith("}Pages") or elem.tag == "Pages":
                if elem.text and elem.text.strip().isdigit():
                    val = int(elem.text.strip())
                    return val if val >= 1 else None
    except Exception:
        return None
    return None


def extract_docx_text(docx_path: Path, exclude_from_ai_index: bool = False) -> dict[str, Any]:
    """
    Extract paragraphs, tables, headers, and footers locally from a Word (.docx) file
    using Python stdlib XML parsing without modifying the stored file.
    """
    raw_bytes = docx_path.read_bytes()
    validate_docx_bytes(raw_bytes, docx_path.name)

    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        page_count = _read_app_page_count(zf)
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

        names = zf.namelist()
        header_parts = sorted(n for n in names if re.fullmatch(r"word/header\d*\.xml", n))
        footer_parts = sorted(n for n in names if re.fullmatch(r"word/footer\d*\.xml", n))
        ordered_parts = [*header_parts, "word/document.xml", *footer_parts]

        all_blocks: list[str] = []
        for part_name in ordered_parts:
            if part_name not in names:
                continue
            try:
                all_blocks.extend(_extract_xml_text(zf.read(part_name)))
            except ET.ParseError:
                continue

    combined_text = "\n\n".join(b for b in all_blocks if b.strip())
    chunks = chunk_pages_text([(1, combined_text)]) if combined_text.strip() else []
    return {
        "page_count": page_count,
        "extraction_method": "docx_xml",
        "ocr_applied": False,
        "extracted_text": combined_text,
        "text_extraction_status": "completed",
        "chunks": chunks,
        "ocr_avg_confidence": None,
    }
