from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.domain import (
    AIDocumentAnalyzeRequest,
    AIDraftRejectRequest,
    AIDraftVerifyRequest,
    AIEmailExtractRequest,
    AIQuotationPdfExtractRequest,
    AISettingsUpdate,
)
from app.services.ai_service import (
    analyze_document,
    extract_quotation_from_email,
    get_ai_status,
    list_ai_drafts,
    list_analyses,
    reject_ai_draft,
    update_ai_settings,
    verify_ai_draft,
)

router = APIRouter(tags=["ai"])


@router.get("/ai/status")
def ai_status_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return get_ai_status(db)


@router.patch("/ai/settings")
def ai_settings_endpoint(payload: AISettingsUpdate, db: Session = Depends(get_db)) -> dict[str, Any]:
    return update_ai_settings(db, payload.model_dump(exclude_unset=True))


@router.get("/ai/analyses")
def list_analyses_endpoint(
    document_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_analyses(db, document_id=document_id)


@router.post("/ai/documents/{document_id}/analyze")
def analyze_document_endpoint(
    document_id: int,
    payload: AIDocumentAnalyzeRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return analyze_document(
        db,
        document_id=document_id,
        analysis_type=payload.analysis_type,
        custom_prompt=payload.custom_prompt,
        model_override=payload.model,
    )


@router.post("/ai/quotations/extract-pdf")
def extract_pdf_quotation_endpoint(
    payload: AIQuotationPdfExtractRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return analyze_document(
        db,
        document_id=payload.document_id,
        analysis_type="extract_quotation",
        family_id=payload.family_id,
        application_id=payload.application_id,
        model_override=payload.model,
    )


@router.post("/ai/quotations/extract-email")
async def extract_email_quotation_multipart(
    file: UploadFile | None = File(default=None),
    email_text: str | None = Form(default=None),
    subject: str | None = Form(default=None),
    sender: str | None = Form(default=None),
    email_date: str | None = Form(default=None),
    family_id: int | None = Form(default=None),
    application_id: int | None = Form(default=None),
    model: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_bytes = await file.read() if file is not None else None
    parsed_date = date.fromisoformat(email_date) if email_date and email_date.strip() else None
    return extract_quotation_from_email(
        db,
        raw_email_bytes=raw_bytes,
        filename=file.filename if file is not None else None,
        pasted_text=email_text,
        subject=subject,
        sender=sender,
        email_date=parsed_date,
        family_id=family_id,
        application_id=application_id,
        model_override=model,
    )


@router.post("/ai/quotations/extract-email-text")
def extract_email_quotation_json(
    payload: AIEmailExtractRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return extract_quotation_from_email(
        db,
        pasted_text=payload.email_text,
        subject=payload.subject,
        sender=payload.sender,
        email_date=payload.email_date,
        family_id=payload.family_id,
        application_id=payload.application_id,
        model_override=payload.model,
    )


@router.get("/ai/drafts")
def list_ai_drafts_endpoint(
    review_status: str | None = Query(default=None),
    target_entity_type: str | None = Query(default=None),
    document_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_ai_drafts(
        db,
        review_status=review_status,
        target_entity_type=target_entity_type,
        document_id=document_id,
    )


@router.post("/ai/drafts/{draft_id}/verify")
def verify_ai_draft_endpoint(
    draft_id: int,
    payload: AIDraftVerifyRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return verify_ai_draft(
        db,
        draft_id=draft_id,
        overrides=payload.overrides if payload else None,
        notes=payload.notes if payload else None,
    )


@router.post("/ai/drafts/{draft_id}/reject")
def reject_ai_draft_endpoint(
    draft_id: int,
    payload: AIDraftRejectRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reject_ai_draft(db, draft_id=draft_id, reason=payload.reason if payload else None)
