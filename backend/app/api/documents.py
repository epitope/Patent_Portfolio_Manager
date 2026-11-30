from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.domain import (
    DocumentLinkRequest,
    DocumentUpdateRequest,
    FolderImportCommitRequest,
    FolderImportPreviewRequest,
    KeywordRulesUpdateRequest,
)
from app.services.document_service import (
    _sanitize_segment,
    add_document_links,
    get_document_detail,
    get_document_file_path,
    open_document_external,
    open_document_in_word,
    remove_document_link,
    reprocess_document_ocr,
    search_documents,
    update_document_metadata,
    upload_document,
    upload_new_version,
    verify_all_documents,
    verify_document_integrity,
)
from app.services.docx_service import DOCX_MIME_TYPE
from app.services.spreadsheet_image_service import XLSX_MIME_TYPE
from app.services.folder_import_service import (
    commit_family_folder_import,
    get_keyword_rules,
    pick_folder_dialog,
    preview_family_folder_import,
    reset_keyword_rules,
    save_keyword_rules,
)
from app.services.ocr_service import render_pdf_page_png

router = APIRouter(tags=["documents"])


def _parse_id_list(raw: str | None) -> list[int]:
    if not raw or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError("Expected JSON array")
        return [int(x) for x in parsed]
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid ID list JSON: {exc}") from exc


@router.get("/documents")
def list_or_search_documents(
    q: str | None = Query(default=None),
    document_type: str | None = Query(default=None),
    family_id: int | None = Query(default=None),
    application_id: int | None = Query(default=None),
    latest_only: bool = Query(default=True),
    ocr_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return search_documents(
        db=db,
        q=q,
        document_type=document_type,
        family_id=family_id,
        application_id=application_id,
        latest_only=latest_only,
        ocr_only=ocr_only,
    )


@router.post("/documents/upload", status_code=201)
async def upload_document_endpoint(
    file: UploadFile = File(...),
    title: str = Form(""),
    document_type: str = Form("Other"),
    document_date: str | None = Form(None),
    tags: str | None = Form(None),
    notes: str | None = Form(None),
    is_confidential: bool = Form(True),
    exclude_from_ai_index: bool = Form(False),
    force_ocr: bool = Form(False),
    family_ids_json: str | None = Form(None),
    application_ids_json: str | None = Form(None),
    link_existing_on_duplicate: bool = Form(False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    file_bytes = await file.read()
    parsed_date = date.fromisoformat(document_date) if document_date and document_date.strip() else None
    family_ids = _parse_id_list(family_ids_json)
    application_ids = _parse_id_list(application_ids_json)
    return upload_document(
        db=db,
        file_bytes=file_bytes,
        filename=file.filename or "document.pdf",
        title=title or (file.filename or "Untitled Document"),
        document_type=document_type,
        family_ids=family_ids,
        application_ids=application_ids,
        document_date=parsed_date,
        tags=tags,
        notes=notes,
        is_confidential=is_confidential,
        exclude_from_ai_index=exclude_from_ai_index,
        force_ocr=force_ocr,
        link_existing_on_duplicate=link_existing_on_duplicate,
    )


@router.post("/documents/verify-all")
def verify_all_documents_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return verify_all_documents(db)


@router.get("/documents/import/keyword-rules")
def get_document_keyword_rules_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_keyword_rules(db)


@router.put("/documents/import/keyword-rules")
def update_document_keyword_rules_endpoint(
    payload: KeywordRulesUpdateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return save_keyword_rules(db, [r.model_dump() for r in payload.rules])


@router.post("/documents/import/keyword-rules/reset")
def reset_document_keyword_rules_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return reset_keyword_rules(db)


@router.post("/documents/import/pick-folder")
def pick_import_folder_endpoint() -> dict[str, Any]:
    return pick_folder_dialog()


@router.post("/documents/import/preview")
def preview_folder_import_endpoint(
    payload: FolderImportPreviewRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return preview_family_folder_import(
        db,
        family_id=payload.family_id,
        folder_path=payload.folder_path,
    )


@router.post("/documents/import/commit")
def commit_folder_import_endpoint(
    payload: FolderImportCommitRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return commit_family_folder_import(db, payload)


@router.get("/documents/{document_id}")
def get_document_endpoint(document_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_document_detail(db, document_id)


@router.patch("/documents/{document_id}")
def update_document_endpoint(
    document_id: int,
    payload: DocumentUpdateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_document_metadata(db, document_id, payload.model_dump(exclude_unset=True))


@router.post("/documents/{document_id}/versions", status_code=201)
async def upload_new_version_endpoint(
    document_id: int,
    file: UploadFile = File(...),
    notes: str | None = Form(None),
    force_ocr: bool = Form(False),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    file_bytes = await file.read()
    return upload_new_version(
        db=db,
        document_id=document_id,
        file_bytes=file_bytes,
        filename=file.filename or "document_v_next.pdf",
        notes=notes,
        force_ocr=force_ocr,
    )


@router.post("/documents/{document_id}/links")
def add_document_links_endpoint(
    document_id: int,
    payload: DocumentLinkRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return add_document_links(
        db=db,
        document_id=document_id,
        family_ids=payload.family_ids,
        application_ids=payload.application_ids,
        link_role=payload.link_role,
    )


@router.delete("/documents/{document_id}/links/{link_id}")
def remove_document_link_endpoint(
    document_id: int,
    link_id: int,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return remove_document_link(db, document_id, link_id)


@router.post("/documents/{document_id}/ocr")
def run_document_ocr_endpoint(
    document_id: int,
    force_ocr: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reprocess_document_ocr(db, document_id, force_ocr=force_ocr)


@router.post("/documents/{document_id}/verify")
def verify_document_endpoint(document_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return verify_document_integrity(db, document_id)


@router.post("/documents/{document_id}/open-in-word")
def open_document_in_word_endpoint(document_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return open_document_in_word(db, document_id)


@router.post("/documents/{document_id}/open-external")
def open_document_external_endpoint(document_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return open_document_external(db, document_id)


@router.get("/documents/{document_id}/file")
def stream_document_file(
    document_id: int,
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc, full_path = get_document_file_path(db, document_id)
    orig = doc.original_filename or full_path.name
    orig_path = Path(orig)
    ascii_name = _sanitize_segment(orig_path.stem, "document") + (orig_path.suffix.lower() or full_path.suffix.lower())
    utf8_name = quote(orig, safe="")
    disp = "attachment" if (download or doc.mime_type in (DOCX_MIME_TYPE, XLSX_MIME_TYPE)) else "inline"
    return FileResponse(
        path=str(full_path),
        media_type=doc.mime_type or "application/pdf",
        headers={"Content-Disposition": f'{disp}; filename="{ascii_name}"; filename*=UTF-8\'\'{utf8_name}'},
    )


@router.get("/documents/{document_id}/pages/{page_number}")
def render_document_page_endpoint(
    document_id: int,
    page_number: int,
    dpi: int = Query(default=150, ge=72, le=300),
    db: Session = Depends(get_db),
) -> Response:
    doc, full_path = get_document_file_path(db, document_id)
    if doc.mime_type != "application/pdf":
        raise HTTPException(
            status_code=400,
            detail="Page rendering is only supported for PDF documents.",
        )
    png_bytes = render_pdf_page_png(full_path, page_number, dpi=dpi)
    return Response(content=png_bytes, media_type="image/png")
