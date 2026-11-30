from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.database import sha256_file
from app.core.vault import require_vault_online
from app.models.documents_system import AuditLog, Document, DocumentChunk, DocumentLink
from app.models.portfolio import PatentApplication, PatentFamily
from app.services.docx_service import DOCX_MIME_TYPE, extract_docx_text, validate_docx_bytes
from app.services.ocr_service import extract_and_ocr_pdf
from app.services.spreadsheet_image_service import (
    JPEG_MIME_TYPE,
    PNG_MIME_TYPE,
    XLSX_MIME_TYPE,
    extract_image_text,
    extract_xlsx_text,
    validate_image_bytes,
    validate_xlsx_bytes,
)

SUPPORTED_DOC_EXTENSIONS = (".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg")


def _sanitize_segment(raw: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", raw.strip())
    cleaned = cleaned.strip("._-")
    return cleaned[:80] or fallback


def _validate_pdf_bytes(file_bytes: bytes, filename: str) -> None:
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    is_pdf_header = file_bytes.lstrip()[:5] == b"%PDF-"
    is_pdf_ext = filename.lower().endswith(".pdf")
    if not (is_pdf_header and is_pdf_ext):
        raise HTTPException(
            status_code=400,
            detail="Only valid PDF (.pdf) documents are accepted for PDF uploads.",
        )


def _validate_supported_document_bytes(file_bytes: bytes, filename: str) -> tuple[str, str]:
    low = (filename or "").lower()
    if low.endswith(".pdf"):
        _validate_pdf_bytes(file_bytes, filename)
        return ".pdf", "application/pdf"
    if low.endswith(".docx"):
        validate_docx_bytes(file_bytes, filename)
        return ".docx", DOCX_MIME_TYPE
    if low.endswith(".xlsx"):
        validate_xlsx_bytes(file_bytes, filename)
        return ".xlsx", XLSX_MIME_TYPE
    if low.endswith((".png", ".jpg", ".jpeg")):
        return validate_image_bytes(file_bytes, filename)
    raise HTTPException(
        status_code=400,
        detail="Only valid PDF (.pdf), Word (.docx), Excel (.xlsx), PNG (.png), and JPEG (.jpg/.jpeg) files are supported.",
    )


def extract_document_text_by_ext(
    target_path: Path,
    ext: str,
    *,
    force_ocr: bool = False,
    exclude_from_ai_index: bool = False,
    temp_dir: Path | None = None,
) -> dict[str, Any]:
    low_ext = ext.lower()
    if low_ext == ".docx":
        return extract_docx_text(target_path, exclude_from_ai_index=exclude_from_ai_index)
    if low_ext == ".xlsx":
        return extract_xlsx_text(target_path, exclude_from_ai_index=exclude_from_ai_index)
    if low_ext in (".png", ".jpg", ".jpeg"):
        return extract_image_text(target_path, exclude_from_ai_index=exclude_from_ai_index)
    return extract_and_ocr_pdf(
        target_path,
        force_ocr=force_ocr,
        exclude_from_ai_index=exclude_from_ai_index,
        temp_dir=temp_dir,
    )


def _compute_vault_relative_path(
    db: Session,
    document_type: str,
    original_filename: str,
    family_ids: list[int],
    application_ids: list[int],
    version_number: int = 1,
) -> str:
    raw_path = Path(original_filename)
    ext = raw_path.suffix.lower()
    if ext not in SUPPORTED_DOC_EXTENSIONS:
        ext = ".pdf"
    safe_stem = _sanitize_segment(raw_path.stem, "document")
    safe_name = f"{safe_stem}{ext}"
    uid = uuid.uuid4().hex[:6]
    prefixed_name = f"v{version_number}_{uid}_{safe_name}"
    type_slug = _sanitize_segment(document_type.lower().replace(" ", "_"), "general")

    if application_ids:
        app = db.get(PatentApplication, application_ids[0])
        if app:
            fam = db.get(PatentFamily, app.family_id)
            fam_seg = _sanitize_segment(fam.internal_ref if fam else f"FAM-{app.family_id}")
            app_label = app.application_number or f"app_{app.id}"
            app_seg = f"{_sanitize_segment(app.jurisdiction_code)}_{_sanitize_segment(app_label)}"
            return f"families/{fam_seg}/{app_seg}/{type_slug}/{prefixed_name}"

    if family_ids:
        fam = db.get(PatentFamily, family_ids[0])
        if fam:
            fam_seg = _sanitize_segment(fam.internal_ref)
            return f"families/{fam_seg}/{type_slug}/{prefixed_name}"

    if document_type.lower() == "quotation":
        return f"quotations/{prefixed_name}"
    if document_type.lower() == "invoice":
        return f"invoices/{prefixed_name}"
    if document_type.lower() == "assignment":
        return f"assignments_and_ownership/{prefixed_name}"
    return f"general/{type_slug}/{prefixed_name}"


def _resolve_vault_file_safe(vault_path_str: str, relative_path: str) -> Path:
    vault_root = Path(vault_path_str).expanduser().resolve()
    candidate = (vault_root / relative_path).resolve()
    if not candidate.is_relative_to(vault_root):
        raise HTTPException(status_code=400, detail="Invalid vault relative path (outside vault boundary).")
    return candidate


def _write_vault_file_atomic(target_path: Path, data: bytes, expected_sha256: str) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.tmp")
    tmp_path.write_bytes(data)
    os.replace(tmp_path, target_path)
    actual_sha = sha256_file(target_path)
    if actual_sha != expected_sha256:
        target_path.unlink(missing_ok=True)
        raise RuntimeError(f"Post-write SHA-256 verification failed: {actual_sha} != {expected_sha256}")


def _validate_link_targets(db: Session, family_ids: list[int], application_ids: list[int]) -> None:
    for fid in family_ids:
        fam = db.get(PatentFamily, fid)
        if not fam or fam.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Patent family {fid} not found.")
    for aid in application_ids:
        app = db.get(PatentApplication, aid)
        if not app or app.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Patent application {aid} not found.")


def _attach_links_idempotent(
    db: Session,
    document_id: int,
    family_ids: list[int],
    application_ids: list[int],
    link_role: str = "primary",
) -> int:
    added = 0
    existing = {
        (l.entity_type, l.entity_id)
        for l in db.execute(select(DocumentLink).where(DocumentLink.document_id == document_id)).scalars().all()
    }
    for fid in dict.fromkeys(family_ids):
        if ("patent_family", fid) not in existing:
            db.add(DocumentLink(document_id=document_id, entity_type="patent_family", entity_id=fid, link_role=link_role))
            existing.add(("patent_family", fid))
            added += 1
    for aid in dict.fromkeys(application_ids):
        if ("patent_application", aid) not in existing:
            db.add(DocumentLink(document_id=document_id, entity_type="patent_application", entity_id=aid, link_role=link_role))
            existing.add(("patent_application", aid))
            added += 1
    return added


def _replace_document_chunks(db: Session, document_id: int, chunks: list[dict[str, Any]]) -> None:
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
    for ch in chunks:
        db.add(
            DocumentChunk(
                document_id=document_id,
                chunk_index=ch["chunk_index"],
                page_start=ch["page_start"],
                page_end=ch["page_end"],
                chunk_text=ch["chunk_text"],
            )
        )


def _enrich_links(db: Session, doc_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not doc_ids:
        return {}
    links = db.execute(select(DocumentLink).where(DocumentLink.document_id.in_(doc_ids))).scalars().all()
    fam_ids = {l.entity_id for l in links if l.entity_type == "patent_family"}
    app_ids = {l.entity_id for l in links if l.entity_type == "patent_application"}

    fam_map = (
        {f.id: f for f in db.execute(select(PatentFamily).where(PatentFamily.id.in_(fam_ids))).scalars().all()}
        if fam_ids
        else {}
    )
    app_map = (
        {a.id: a for a in db.execute(select(PatentApplication).where(PatentApplication.id.in_(app_ids))).scalars().all()}
        if app_ids
        else {}
    )
    extra_fam_ids = {a.family_id for a in app_map.values() if a.family_id not in fam_map}
    if extra_fam_ids:
        for f in db.execute(select(PatentFamily).where(PatentFamily.id.in_(extra_fam_ids))).scalars().all():
            fam_map[f.id] = f

    out: dict[int, list[dict[str, Any]]] = {did: [] for did in doc_ids}
    for l in links:
        label = f"{l.entity_type} #{l.entity_id}"
        sublabel = None
        if l.entity_type == "patent_family" and l.entity_id in fam_map:
            f = fam_map[l.entity_id]
            label = f"{f.internal_ref} · {f.short_name or f.title[:48]}"
        elif l.entity_type == "patent_application" and l.entity_id in app_map:
            a = app_map[l.entity_id]
            f = fam_map.get(a.family_id)
            label = f"[{a.jurisdiction_code}] {a.application_number or f'App #{a.id}'}"
            sublabel = f.internal_ref if f else None
        out[l.document_id].append(
            {
                "id": l.id,
                "entity_type": l.entity_type,
                "entity_id": l.entity_id,
                "link_role": l.link_role,
                "label": label,
                "sublabel": sublabel,
            }
        )
    return out


def _serialize_document_summary(
    doc: Document,
    links: list[dict[str, Any]],
    chunk_count: int,
    snippet: str | None = None,
    matched_page: int | None = None,
) -> dict[str, Any]:
    return {
        "id": doc.id,
        "document_type": doc.document_type,
        "title": doc.title,
        "original_filename": doc.original_filename,
        "original_source_path": doc.original_source_path,
        "vault_relative_path": doc.vault_relative_path,
        "mime_type": doc.mime_type,
        "file_size_bytes": doc.file_size_bytes,
        "sha256_hash": doc.sha256_hash,
        "version_number": doc.version_number,
        "parent_document_id": doc.parent_document_id,
        "is_latest_version": doc.is_latest_version,
        "page_count": doc.page_count,
        "extraction_method": doc.extraction_method,
        "ocr_applied": doc.ocr_applied,
        "document_date": doc.document_date.isoformat() if doc.document_date else None,
        "tags": doc.tags,
        "notes": doc.notes,
        "is_confidential": doc.is_confidential,
        "exclude_from_ai_index": doc.exclude_from_ai_index,
        "text_extraction_status": doc.text_extraction_status,
        "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
        "links": links,
        "chunk_count": chunk_count,
        "lm_studio_ready": (not doc.exclude_from_ai_index) and chunk_count > 0,
        "snippet": snippet,
        "matched_page": matched_page,
    }


def _build_safe_fts_query(raw_query: str) -> str:
    tokens = re.findall(r"[\w._/-]+", raw_query.strip(), flags=re.UNICODE)
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"*' for tok in tokens)


def search_documents(
    db: Session,
    q: str | None = None,
    document_type: str | None = None,
    family_id: int | None = None,
    application_id: int | None = None,
    latest_only: bool = True,
    ocr_only: bool = False,
) -> list[dict[str, Any]]:
    """
    Query documents locally using SQLite FTS5 full-text search + metadata filters.
    Works 100% locally and remains searchable even when the external Document Vault is offline.
    """
    snippets_by_id: dict[int, str] = {}
    rank_order: dict[int, int] = {}
    search_tokens = re.findall(r"[\w._/-]+", (q or "").strip().lower(), flags=re.UNICODE)

    if q and q.strip():
        fts_expr = _build_safe_fts_query(q)
        if not fts_expr:
            return []
        fts_rows = db.execute(
            text(
                """
                SELECT rowid, snippet(documents_fts, 2, '[[MATCH]]', '[[/MATCH]]', ' … ', 28) AS snip
                FROM documents_fts
                WHERE documents_fts MATCH :expr
                ORDER BY bm25(documents_fts) ASC
                """
            ),
            {"expr": fts_expr},
        ).all()
        if not fts_rows:
            return []
        for idx, (doc_id, snip) in enumerate(fts_rows):
            snippets_by_id[int(doc_id)] = str(snip or "")
            rank_order[int(doc_id)] = idx

    stmt = select(Document)
    if q and q.strip():
        stmt = stmt.where(Document.id.in_(list(snippets_by_id.keys())))
    if document_type:
        stmt = stmt.where(Document.document_type == document_type)
    if latest_only:
        stmt = stmt.where(Document.is_latest_version.is_(True))
    if ocr_only:
        stmt = stmt.where(Document.ocr_applied.is_(True))

    if family_id is not None or application_id is not None:
        link_subq = select(DocumentLink.document_id)
        if family_id is not None and application_id is not None:
            link_subq = link_subq.where(
                ((DocumentLink.entity_type == "patent_family") & (DocumentLink.entity_id == family_id))
                | ((DocumentLink.entity_type == "patent_application") & (DocumentLink.entity_id == application_id))
            )
        elif family_id is not None:
            # Match links directly to the family OR links to any application belonging to that family
            fam_app_ids = select(PatentApplication.id).where(PatentApplication.family_id == family_id)
            link_subq = link_subq.where(
                ((DocumentLink.entity_type == "patent_family") & (DocumentLink.entity_id == family_id))
                | ((DocumentLink.entity_type == "patent_application") & (DocumentLink.entity_id.in_(fam_app_ids)))
            )
        else:
            link_subq = link_subq.where(
                (DocumentLink.entity_type == "patent_application") & (DocumentLink.entity_id == application_id)
            )
        stmt = stmt.where(Document.id.in_(link_subq))

    docs = list(db.execute(stmt.order_by(Document.uploaded_at.desc(), Document.id.desc())).scalars().all())
    if rank_order:
        docs.sort(key=lambda d: rank_order.get(d.id, 999999))

    doc_ids = [d.id for d in docs]
    links_by_doc = _enrich_links(db, doc_ids)

    chunk_counts: dict[int, int] = {}
    matched_pages: dict[int, int] = {}
    if doc_ids:
        cnt_rows = db.execute(
            select(DocumentChunk.document_id, func.count(DocumentChunk.id))
            .where(DocumentChunk.document_id.in_(doc_ids))
            .group_by(DocumentChunk.document_id)
        ).all()
        chunk_counts = {int(did): int(cnt) for did, cnt in cnt_rows}

        if search_tokens:
            all_chunks = (
                db.execute(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id.in_(doc_ids))
                    .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
                )
                .scalars()
                .all()
            )
            for ch in all_chunks:
                if ch.document_id in matched_pages:
                    continue
                low = ch.chunk_text.lower()
                if any(tok in low for tok in search_tokens):
                    matched_pages[ch.document_id] = ch.page_start or 1

    return [
        _serialize_document_summary(
            d,
            links=links_by_doc.get(d.id, []),
            chunk_count=chunk_counts.get(d.id, 0),
            snippet=snippets_by_id.get(d.id),
            matched_page=matched_pages.get(d.id),
        )
        for d in docs
    ]


def upload_document(
    db: Session,
    file_bytes: bytes,
    filename: str,
    title: str,
    document_type: str,
    family_ids: list[int],
    application_ids: list[int],
    document_date: date | None = None,
    tags: str | None = None,
    notes: str | None = None,
    is_confidential: bool = True,
    exclude_from_ai_index: bool = False,
    force_ocr: bool = False,
    link_existing_on_duplicate: bool = False,
    original_source_path: str | None = None,
) -> dict[str, Any]:
    health = require_vault_online(db, write=True)
    ext, mime_type = _validate_supported_document_bytes(file_bytes, filename)
    _validate_link_targets(db, family_ids, application_ids)

    sha256_hash = hashlib.sha256(file_bytes).hexdigest()
    existing = db.execute(select(Document).where(Document.sha256_hash == sha256_hash)).scalars().first()
    if existing:
        if not link_existing_on_duplicate:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "duplicate_file",
                    "existing_document_id": existing.id,
                    "existing_title": existing.title,
                    "vault_relative_path": existing.vault_relative_path,
                    "sha256_hash": sha256_hash,
                    "message": (
                        f"Identical document already stored in Vault as '{existing.title}' (v{existing.version_number}). "
                        "Link the existing document instead to avoid storing duplicate files."
                    ),
                },
            )
        added = _attach_links_idempotent(db, existing.id, family_ids, application_ids)
        db.add(
            AuditLog(
                action="document_linked_existing",
                entity_type="document",
                entity_id=str(existing.id),
                detail_json=json.dumps({"added_links": added, "family_ids": family_ids, "application_ids": application_ids}),
            )
        )
        db.commit()
        return {"duplicate_linked": True, "document": get_document_detail(db, existing.id)}

    vault_root = Path(health["vault_path"]).expanduser().resolve()
    rel_path = _compute_vault_relative_path(db, document_type, filename, family_ids, application_ids, version_number=1)
    target_path = _resolve_vault_file_safe(str(vault_root), rel_path)
    _write_vault_file_atomic(target_path, file_bytes, sha256_hash)

    try:
        extraction = extract_document_text_by_ext(
            target_path,
            ext,
            force_ocr=force_ocr,
            exclude_from_ai_index=exclude_from_ai_index,
            temp_dir=vault_root,
        )
        doc = Document(
            document_type=document_type,
            title=title.strip() or filename,
            original_filename=Path(filename).name,
            original_source_path=original_source_path,
            vault_relative_path=rel_path,
            mime_type=mime_type,
            file_size_bytes=len(file_bytes),
            sha256_hash=sha256_hash,
            version_number=1,
            parent_document_id=None,
            is_latest_version=True,
            page_count=extraction["page_count"],
            extraction_method=extraction["extraction_method"],
            ocr_applied=extraction["ocr_applied"],
            document_date=document_date,
            tags=tags,
            notes=notes,
            is_confidential=is_confidential,
            exclude_from_ai_index=exclude_from_ai_index,
            extracted_text=extraction["extracted_text"],
            text_extraction_status=extraction["text_extraction_status"],
        )
        db.add(doc)
        db.flush()

        _replace_document_chunks(db, doc.id, extraction["chunks"])
        _attach_links_idempotent(db, doc.id, family_ids, application_ids)
        db.add(
            AuditLog(
                action="document_uploaded",
                entity_type="document",
                entity_id=str(doc.id),
                detail_json=json.dumps(
                    {
                        "vault_relative_path": rel_path,
                        "sha256": sha256_hash,
                        "mime_type": mime_type,
                        "extraction_method": extraction["extraction_method"],
                        "ocr_applied": extraction["ocr_applied"],
                        "page_count": extraction["page_count"],
                    }
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        target_path.unlink(missing_ok=True)
        raise

    return {"duplicate_linked": False, "document": get_document_detail(db, doc.id)}


def upload_new_version(
    db: Session,
    document_id: int,
    file_bytes: bytes,
    filename: str,
    notes: str | None = None,
    force_ocr: bool = False,
) -> dict[str, Any]:
    health = require_vault_online(db, write=True)
    ext, mime_type = _validate_supported_document_bytes(file_bytes, filename)

    current = db.get(Document, document_id)
    if not current:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")

    sha256_hash = hashlib.sha256(file_bytes).hexdigest()
    dup = db.execute(select(Document).where(Document.sha256_hash == sha256_hash)).scalars().first()
    if dup:
        raise HTTPException(
            status_code=409,
            detail=f"Uploaded file is identical (SHA-256) to existing document #{dup.id} ('{dup.title}' v{dup.version_number}).",
        )

    root_id = current.parent_document_id or current.id
    chain = (
        db.execute(
            select(Document).where((Document.id == root_id) | (Document.parent_document_id == root_id))
        )
        .scalars()
        .all()
    )
    next_ver = max(d.version_number for d in chain) + 1

    vault_root = Path(health["vault_path"]).expanduser().resolve()
    parent_dir = Path(current.vault_relative_path).parent.as_posix()
    safe_stem = _sanitize_segment(Path(filename).stem, "document")
    safe_name = f"{safe_stem}{ext}"
    rel_path = f"{parent_dir}/v{next_ver}_{uuid.uuid4().hex[:6]}_{safe_name}".lstrip("./")
    target_path = _resolve_vault_file_safe(str(vault_root), rel_path)
    _write_vault_file_atomic(target_path, file_bytes, sha256_hash)

    try:
        extraction = extract_document_text_by_ext(
            target_path,
            ext,
            force_ocr=force_ocr,
            exclude_from_ai_index=current.exclude_from_ai_index,
            temp_dir=vault_root,
        )
        for prev in chain:
            prev.is_latest_version = False

        new_doc = Document(
            document_type=current.document_type,
            title=current.title,
            original_filename=Path(filename).name,
            vault_relative_path=rel_path,
            mime_type=mime_type,
            file_size_bytes=len(file_bytes),
            sha256_hash=sha256_hash,
            version_number=next_ver,
            parent_document_id=root_id,
            is_latest_version=True,
            page_count=extraction["page_count"],
            extraction_method=extraction["extraction_method"],
            ocr_applied=extraction["ocr_applied"],
            document_date=current.document_date,
            tags=current.tags,
            notes=notes if notes is not None else current.notes,
            is_confidential=current.is_confidential,
            exclude_from_ai_index=current.exclude_from_ai_index,
            extracted_text=extraction["extracted_text"],
            text_extraction_status=extraction["text_extraction_status"],
        )
        db.add(new_doc)
        db.flush()

        _replace_document_chunks(db, new_doc.id, extraction["chunks"])
        prior_links = db.execute(select(DocumentLink).where(DocumentLink.document_id == current.id)).scalars().all()
        for pl in prior_links:
            db.add(
                DocumentLink(
                    document_id=new_doc.id,
                    entity_type=pl.entity_type,
                    entity_id=pl.entity_id,
                    link_role=pl.link_role,
                )
            )
        db.add(
            AuditLog(
                action="document_version_uploaded",
                entity_type="document",
                entity_id=str(new_doc.id),
                detail_json=json.dumps(
                    {
                        "root_document_id": root_id,
                        "previous_document_id": current.id,
                        "version_number": next_ver,
                        "preserved_original_path": current.vault_relative_path,
                        "new_path": rel_path,
                    }
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        target_path.unlink(missing_ok=True)
        raise

    return get_document_detail(db, new_doc.id)


def get_document_detail(db: Session, document_id: int) -> dict[str, Any]:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")

    root_id = doc.parent_document_id or doc.id
    versions = (
        db.execute(
            select(Document)
            .where((Document.id == root_id) | (Document.parent_document_id == root_id))
            .order_by(Document.version_number.desc(), Document.id.desc())
        )
        .scalars()
        .all()
    )
    links = _enrich_links(db, [doc.id]).get(doc.id, [])
    chunk_count = db.execute(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc.id)).scalar_one()

    base = _serialize_document_summary(doc, links=links, chunk_count=chunk_count)
    base["extracted_text"] = doc.extracted_text or ""
    base["versions"] = [
        {
            "id": v.id,
            "version_number": v.version_number,
            "is_latest_version": v.is_latest_version,
            "original_filename": v.original_filename,
            "vault_relative_path": v.vault_relative_path,
            "file_size_bytes": v.file_size_bytes,
            "sha256_hash": v.sha256_hash,
            "ocr_applied": v.ocr_applied,
            "extraction_method": v.extraction_method,
            "uploaded_at": v.uploaded_at.isoformat() if v.uploaded_at else None,
            "notes": v.notes,
        }
        for v in versions
    ]
    return base


def update_document_metadata(db: Session, document_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    # Requirement #8: block document modifications when external vault is unavailable
    require_vault_online(db, write=True)
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")

    for field in ("title", "document_type", "document_date", "tags", "notes", "is_confidential", "exclude_from_ai_index"):
        if field in updates and updates[field] is not None:
            setattr(doc, field, updates[field])
    db.add(
        AuditLog(
            action="document_metadata_updated",
            entity_type="document",
            entity_id=str(doc.id),
            detail_json=json.dumps({k: str(v) for k, v in updates.items() if v is not None}),
        )
    )
    db.commit()
    return get_document_detail(db, doc.id)


def add_document_links(
    db: Session,
    document_id: int,
    family_ids: list[int],
    application_ids: list[int],
    link_role: str = "associated",
) -> dict[str, Any]:
    require_vault_online(db, write=True)
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    _validate_link_targets(db, family_ids, application_ids)
    added = _attach_links_idempotent(db, doc.id, family_ids, application_ids, link_role=link_role)
    db.add(
        AuditLog(
            action="document_links_added",
            entity_type="document",
            entity_id=str(doc.id),
            detail_json=json.dumps({"added": added, "family_ids": family_ids, "application_ids": application_ids}),
        )
    )
    db.commit()
    return get_document_detail(db, doc.id)


def remove_document_link(db: Session, document_id: int, link_id: int) -> dict[str, Any]:
    require_vault_online(db, write=True)
    link = db.get(DocumentLink, link_id)
    if not link or link.document_id != document_id:
        raise HTTPException(status_code=404, detail=f"Document link {link_id} not found.")
    db.delete(link)
    db.commit()
    return get_document_detail(db, document_id)


def reprocess_document_ocr(db: Session, document_id: int, force_ocr: bool = True) -> dict[str, Any]:
    health = require_vault_online(db, write=True)
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    if doc.mime_type not in ("application/pdf", PNG_MIME_TYPE, JPEG_MIME_TYPE):
        raise HTTPException(
            status_code=400,
            detail="OCR is only applicable to PDF documents and PNG/JPEG images; Word (.docx), Excel (.xlsx), and email text are already extracted natively.",
        )
    vault_root = Path(health["vault_path"]).expanduser().resolve()
    full_path = _resolve_vault_file_safe(str(vault_root), doc.vault_relative_path)
    if not full_path.exists():
        raise HTTPException(status_code=404, detail=f"Vault file missing at {doc.vault_relative_path}")

    if doc.mime_type in (PNG_MIME_TYPE, JPEG_MIME_TYPE):
        extraction = extract_image_text(
            full_path,
            exclude_from_ai_index=doc.exclude_from_ai_index,
        )
    else:
        extraction = extract_and_ocr_pdf(
            full_path,
            force_ocr=force_ocr,
            exclude_from_ai_index=doc.exclude_from_ai_index,
            temp_dir=vault_root,
        )
    doc.page_count = extraction["page_count"]
    doc.extraction_method = extraction["extraction_method"]
    doc.ocr_applied = extraction["ocr_applied"]
    doc.extracted_text = extraction["extracted_text"]
    doc.text_extraction_status = extraction["text_extraction_status"]
    _replace_document_chunks(db, doc.id, extraction["chunks"])
    db.add(
        AuditLog(
            action="document_ocr_reprocessed",
            entity_type="document",
            entity_id=str(doc.id),
            detail_json=json.dumps({"extraction_method": doc.extraction_method, "ocr_applied": doc.ocr_applied}),
        )
    )
    db.commit()
    return get_document_detail(db, doc.id)


def get_document_file_path(db: Session, document_id: int) -> tuple[Document, Path]:
    health = require_vault_online(db, write=False)
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    full_path = _resolve_vault_file_safe(health["vault_path"], doc.vault_relative_path)
    if not full_path.exists():
        raise HTTPException(status_code=404, detail=f"Vault file missing at {doc.vault_relative_path}")
    return doc, full_path


def _launch_with_mac_app(
    full_path: Path,
    preferred_app: str | None,
    launcher: Callable[[list[str]], Any] | None = None,
) -> str:
    def _default_launcher(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=15)

    run_cmd = launcher or _default_launcher
    if preferred_app:
        res = run_cmd(["/usr/bin/open", "-a", preferred_app, str(full_path)])
        if getattr(res, "returncode", 0) == 0:
            return preferred_app
        res_fallback = run_cmd(["/usr/bin/open", str(full_path)])
        if getattr(res_fallback, "returncode", 0) == 0:
            return "default_app"
        err_msg = (getattr(res_fallback, "stderr", "") or getattr(res, "stderr", "") or "Unable to open file").strip()
        raise HTTPException(status_code=500, detail=f"Failed to open document externally: {err_msg}")

    res_default = run_cmd(["/usr/bin/open", str(full_path)])
    if getattr(res_default, "returncode", 0) != 0:
        err_msg = (getattr(res_default, "stderr", "") or "Unable to open file").strip()
        raise HTTPException(status_code=500, detail=f"Failed to open document externally: {err_msg}")
    return "default_app"


def open_document_in_word(
    db: Session,
    document_id: int,
    launcher: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    """
    Open a Word (.docx) draft stored in the local Vault using Microsoft Word on macOS
    (or the system default application if Microsoft Word is not installed).
    Strictly validates the file resides inside the online Vault before launching.
    """
    doc, full_path = get_document_file_path(db, document_id)
    if doc.mime_type != DOCX_MIME_TYPE or full_path.suffix.lower() != ".docx":
        raise HTTPException(
            status_code=400,
            detail="Open in Word is only available for Word (.docx) documents.",
        )

    opened_with = _launch_with_mac_app(full_path, "Microsoft Word", launcher=launcher)
    db.add(
        AuditLog(
            action="document_opened_in_word",
            entity_type="document",
            entity_id=str(doc.id),
            detail_json=json.dumps(
                {
                    "opened_with": opened_with,
                    "vault_relative_path": doc.vault_relative_path,
                    "original_filename": doc.original_filename,
                }
            ),
        )
    )
    db.commit()
    return {
        "opened": True,
        "opened_with": opened_with,
        "document_id": doc.id,
        "original_filename": doc.original_filename,
        "vault_relative_path": doc.vault_relative_path,
    }


def open_document_external(
    db: Session,
    document_id: int,
    launcher: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    """
    Open a stored Vault document (.docx, .xlsx, .pdf, .png, .jpg/.jpeg) in its
    macOS native application (Word, Excel, or default viewer).
    """
    doc, full_path = get_document_file_path(db, document_id)
    preferred_app: str | None = None
    if doc.mime_type == DOCX_MIME_TYPE and full_path.suffix.lower() == ".docx":
        preferred_app = "Microsoft Word"
    elif doc.mime_type == XLSX_MIME_TYPE and full_path.suffix.lower() == ".xlsx":
        preferred_app = "Microsoft Excel"

    opened_with = _launch_with_mac_app(full_path, preferred_app, launcher=launcher)
    db.add(
        AuditLog(
            action="document_opened_external",
            entity_type="document",
            entity_id=str(doc.id),
            detail_json=json.dumps(
                {
                    "opened_with": opened_with,
                    "mime_type": doc.mime_type,
                    "vault_relative_path": doc.vault_relative_path,
                    "original_filename": doc.original_filename,
                }
            ),
        )
    )
    db.commit()
    return {
        "opened": True,
        "opened_with": opened_with,
        "document_id": doc.id,
        "original_filename": doc.original_filename,
        "vault_relative_path": doc.vault_relative_path,
    }


def verify_document_integrity(db: Session, document_id: int) -> dict[str, Any]:
    health = require_vault_online(db, write=False)
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    full_path = _resolve_vault_file_safe(health["vault_path"], doc.vault_relative_path)
    if not full_path.exists():
        return {
            "document_id": doc.id,
            "title": doc.title,
            "vault_relative_path": doc.vault_relative_path,
            "valid": False,
            "issue": "missing_file",
            "expected_sha256": doc.sha256_hash,
            "actual_sha256": None,
        }
    actual_sha = sha256_file(full_path)
    actual_size = full_path.stat().st_size
    valid = actual_sha == doc.sha256_hash and actual_size == doc.file_size_bytes
    return {
        "document_id": doc.id,
        "title": doc.title,
        "vault_relative_path": doc.vault_relative_path,
        "valid": valid,
        "issue": None if valid else "sha256_mismatch",
        "expected_sha256": doc.sha256_hash,
        "actual_sha256": actual_sha,
        "expected_size": doc.file_size_bytes,
        "actual_size": actual_size,
    }


def store_vault_email_document(
    db: Session,
    *,
    raw_bytes: bytes,
    filename: str,
    title: str,
    extracted_text: str,
    mime_type: str = "message/rfc822",
    document_date: date | None = None,
    notes: str | None = None,
    family_ids: list[int] | None = None,
    application_ids: list[int] | None = None,
) -> tuple[Document, Path | None]:
    """
    Archive an imported email (.eml or plain-text correspondence) in the local Vault
    with SHA-256 deduplication and full-text indexing. Returns (doc, newly_created_path_or_None).
    Does NOT commit the session so callers can include AI analysis + drafts in one transaction.
    """
    health = require_vault_online(db, write=True)
    fids = list(family_ids or [])
    aids = list(application_ids or [])
    _validate_link_targets(db, fids, aids)

    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()
    existing = db.execute(select(Document).where(Document.sha256_hash == sha256_hash)).scalars().first()
    if existing:
        _attach_links_idempotent(db, existing.id, fids, aids)
        return existing, None

    vault_root = Path(health["vault_path"]).expanduser().resolve()
    safe_name = _sanitize_segment(Path(filename).name, "quotation_email.eml")
    ext = ".eml" if mime_type == "message/rfc822" else ".txt"
    if not safe_name.lower().endswith((".eml", ".txt")):
        safe_name += ext
    uid = uuid.uuid4().hex[:6]
    rel_path = f"quotations/emails/v1_{uid}_{safe_name}"
    target_path = _resolve_vault_file_safe(str(vault_root), rel_path)
    _write_vault_file_atomic(target_path, raw_bytes, sha256_hash)

    doc = Document(
        document_type="Quotation Email",
        title=title.strip()[:240] or safe_name,
        original_filename=Path(filename).name[:260] or safe_name,
        vault_relative_path=rel_path,
        mime_type=mime_type,
        file_size_bytes=len(raw_bytes),
        sha256_hash=sha256_hash,
        version_number=1,
        parent_document_id=None,
        is_latest_version=True,
        page_count=1,
        extraction_method="email_parser",
        ocr_applied=False,
        document_date=document_date,
        notes=notes,
        is_confidential=True,
        exclude_from_ai_index=False,
        extracted_text=extracted_text,
        text_extraction_status="completed",
    )
    db.add(doc)
    db.flush()
    _replace_document_chunks(
        db,
        doc.id,
        [{"chunk_index": 0, "page_start": 1, "page_end": 1, "chunk_text": extracted_text}],
    )
    _attach_links_idempotent(db, doc.id, fids, aids)
    return doc, target_path


def verify_all_documents(db: Session) -> dict[str, Any]:
    require_vault_online(db, write=False)
    docs = db.execute(select(Document).order_by(Document.id.asc())).scalars().all()
    results = [verify_document_integrity(db, d.id) for d in docs]
    valid_count = sum(1 for r in results if r["valid"])
    return {
        "total_documents": len(results),
        "valid_count": valid_count,
        "invalid_count": len(results) - valid_count,
        "all_valid": valid_count == len(results),
        "results": results,
    }
