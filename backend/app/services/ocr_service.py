from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pymupdf
from fastapi import HTTPException

VISION_OCR_BIN = Path(__file__).resolve().parents[1] / "tools" / "vision_ocr"


def chunk_pages_text(
    page_texts: list[tuple[int, str]],
    chunk_size: int = 1200,
    overlap: int = 150,
) -> list[dict[str, Any]]:
    """
    Create page-cited overlapping text chunks suitable for both FTS5 page lookup
    and future local AI retrieval (Phase 5 LM Studio RAG).
    """
    chunks: list[dict[str, Any]] = []
    buf = ""
    buf_start_page: int | None = None
    buf_end_page: int | None = None

    def flush_chunk(text: str, p_start: int, p_end: int) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        chunks.append(
            {
                "chunk_index": len(chunks),
                "page_start": p_start,
                "page_end": p_end,
                "chunk_text": cleaned,
            }
        )

    for page_num, raw_text in page_texts:
        txt = raw_text.strip()
        if not txt:
            continue

        # Split oversized individual pages cleanly
        segments: list[str] = []
        if len(txt) <= chunk_size:
            segments.append(txt)
        else:
            step = max(chunk_size - overlap, 200)
            pos = 0
            while pos < len(txt):
                segments.append(txt[pos : pos + chunk_size])
                pos += step

        for seg in segments:
            if not buf:
                buf = seg
                buf_start_page = page_num
                buf_end_page = page_num
            elif len(buf) + len(seg) + 2 <= chunk_size:
                buf = f"{buf}\n\n{seg}"
                buf_end_page = page_num
            else:
                assert buf_start_page is not None and buf_end_page is not None
                flush_chunk(buf, buf_start_page, buf_end_page)
                tail = buf[-overlap:].strip() if overlap > 0 and len(buf) > overlap else ""
                buf = f"{tail}\n\n{seg}".strip() if tail else seg
                buf_start_page = page_num if not tail else buf_end_page
                buf_end_page = page_num

    if buf and buf_start_page is not None and buf_end_page is not None:
        flush_chunk(buf, buf_start_page, buf_end_page)

    return chunks


def _run_local_vision_ocr_on_png(png_path: Path) -> tuple[str, float]:
    if not VISION_OCR_BIN.exists():
        raise RuntimeError(f"Local Apple Vision OCR binary missing at {VISION_OCR_BIN}")
    proc = subprocess.run(
        [str(VISION_OCR_BIN), str(png_path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    parsed = json.loads(proc.stdout)
    return str(parsed.get("text") or "").strip(), float(parsed.get("avg_confidence") or 0.0)


def extract_and_ocr_pdf(
    pdf_path: Path,
    force_ocr: bool = False,
    exclude_from_ai_index: bool = False,
    temp_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Extract text locally from a PDF using PyMuPDF and automatically run 100% local
    Apple Vision OCR on scanned/image-only pages (or all pages if force_ocr=True).
    Never transmits any document content externally.
    """
    doc = pymupdf.open(str(pdf_path))
    try:
        page_count = doc.page_count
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

        page_texts: list[tuple[int, str]] = []
        ocr_pages = 0
        native_only_pages = 0
        confidences: list[float] = []

        for idx in range(page_count):
            page_num = idx + 1
            page = doc.load_page(idx)
            native_text = (page.get_text("text") or "").strip()

            needs_ocr = force_ocr or (
                len(native_text) < 25
                and (len(page.get_images()) > 0 or len(page.get_drawings()) > 0 or len(native_text) == 0)
            )

            chosen_text = native_text
            used_ocr_here = False

            if needs_ocr:
                stage_parent = temp_dir if (temp_dir and temp_dir.exists()) else None
                with tempfile.TemporaryDirectory(dir=stage_parent, prefix=".ocr_") as tdir:
                    png_path = Path(tdir) / f"page_{page_num}.png"
                    pix = page.get_pixmap(dpi=220)
                    pix.save(str(png_path))
                    ocr_text, conf = _run_local_vision_ocr_on_png(png_path)
                    if ocr_text and (force_ocr or len(ocr_text) > len(native_text)):
                        chosen_text = ocr_text
                        used_ocr_here = True
                        confidences.append(conf)

            if chosen_text:
                if used_ocr_here:
                    ocr_pages += 1
                else:
                    native_only_pages += 1
                page_texts.append((page_num, chosen_text))
            else:
                page_texts.append((page_num, ""))

        if ocr_pages == 0:
            method = "native_pdf"
        elif native_only_pages == 0:
            method = "vision_ocr"
        else:
            method = "hybrid_pdf_ocr"

        combined_text = "\n\n".join(
            f"--- Page {p} ---\n{txt}" for p, txt in page_texts if txt.strip()
        )
        chunks = chunk_pages_text(page_texts)
        avg_conf = round(sum(confidences) / len(confidences), 3) if confidences else None

        return {
            "page_count": page_count,
            "extraction_method": method,
            "ocr_applied": ocr_pages > 0,
            "extracted_text": combined_text,
            "text_extraction_status": "completed",
            "chunks": chunks,
            "ocr_avg_confidence": avg_conf,
        }
    finally:
        doc.close()


def render_pdf_page_png(pdf_path: Path, page_number: int, dpi: int = 150) -> bytes:
    """Render a single PDF page to PNG bytes completely in memory."""
    safe_dpi = max(72, min(dpi, 300))
    doc = pymupdf.open(str(pdf_path))
    try:
        if page_number < 1 or page_number > doc.page_count:
            raise HTTPException(
                status_code=400,
                detail=f"Page {page_number} out of range (1..{doc.page_count}).",
            )
        page = doc.load_page(page_number - 1)
        return page.get_pixmap(dpi=safe_dpi).tobytes("png")
    finally:
        doc.close()
