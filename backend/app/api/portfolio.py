from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.deadlines import Deadline, DeadlineRule
from app.models.documents_system import AuditLog, Document, DocumentLink
from app.models.parties import (
    ApplicationApplicant,
    ApplicationAttorney,
    ApplicationInventor,
    ApplicationOwnership,
    Attorney,
    LawFirm,
    LegalEntity,
    Person,
)
from app.models.portfolio import (
    ApplicationRelationship,
    Jurisdiction,
    PatentApplication,
    PatentFamily,
    ProsecutionEvent,
)
from app.schemas.domain import (
    AddApplicantRequest,
    AddInventorRequest,
    AssignAttorneyRequest,
    EndAttorneyAssignmentRequest,
    JurisdictionCreate,
    JurisdictionOut,
    OwnershipTransferRequest,
    PatentApplicationCreate,
    PatentApplicationOut,
    PatentApplicationUpdate,
    PatentFamilyCreate,
    PatentFamilyOut,
    PatentFamilyUpdate,
    ProsecutionEventCreate,
    ProsecutionEventOut,
    RelationshipCreate,
    RelationshipOut,
)
from app.services.deadline_engine import enrich_deadline_dict
from app.services.financial_service import get_application_financial_summary
from app.services.party_history import (
    add_applicant_to_application,
    add_inventor_to_application,
    assign_attorney_to_application,
    end_attorney_assignment,
    transfer_ownership,
)

router = APIRouter(tags=["portfolio"])


# --- Jurisdictions ---
@router.get("/jurisdictions", response_model=list[JurisdictionOut])
def list_jurisdictions(db: Session = Depends(get_db)) -> list[Jurisdiction]:
    return list(db.execute(select(Jurisdiction).order_by(Jurisdiction.code.asc())).scalars().all())


@router.post("/jurisdictions", response_model=JurisdictionOut, status_code=201)
def create_jurisdiction(payload: JurisdictionCreate, db: Session = Depends(get_db)) -> Jurisdiction:
    existing = db.get(Jurisdiction, payload.code.upper())
    if existing:
        raise HTTPException(status_code=409, detail=f"Jurisdiction {payload.code} already exists")
    row = Jurisdiction(
        code=payload.code.upper(),
        name=payload.name,
        default_currency=payload.default_currency.upper(),
        default_language=payload.default_language,
        notes=payload.notes,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# --- Patent Families ---
@router.get("/families")
def list_families(
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(PatentFamily).where(PatentFamily.deleted_at.is_(None)).order_by(PatentFamily.internal_ref.asc())
    families = list(db.execute(stmt).scalars().all())
    if q:
        ql = q.lower()
        families = [
            f
            for f in families
            if ql in f.internal_ref.lower()
            or ql in f.title.lower()
            or (f.short_name and ql in f.short_name.lower())
            or (f.technology_area and ql in f.technology_area.lower())
        ]

    apps = (
        db.execute(select(PatentApplication).where(PatentApplication.deleted_at.is_(None)))
        .scalars()
        .all()
    )
    apps_by_fam: dict[int, list[PatentApplication]] = {}
    for a in apps:
        apps_by_fam.setdefault(a.family_id, []).append(a)

    results: list[dict[str, Any]] = []
    for fam in families:
        f_apps = apps_by_fam.get(fam.id, [])
        jurisdictions = sorted({a.jurisdiction_code for a in f_apps})
        results.append(
            {
                **PatentFamilyOut.model_validate(fam).model_dump(),
                "application_count": len(f_apps),
                "granted_count": sum(1 for a in f_apps if a.status == "granted"),
                "jurisdictions": jurisdictions,
            }
        )
    return results


@router.post("/families", response_model=PatentFamilyOut, status_code=201)
def create_family(payload: PatentFamilyCreate, db: Session = Depends(get_db)) -> PatentFamily:
    fam = PatentFamily(**payload.model_dump())
    db.add(fam)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Family internal_ref '{payload.internal_ref}' already exists") from exc
    db.add(
        AuditLog(
            action="family_created",
            entity_type="patent_family",
            entity_id=str(fam.id),
            detail_json=json.dumps({"internal_ref": fam.internal_ref}),
        )
    )
    db.commit()
    db.refresh(fam)
    return fam


@router.get("/families/{family_id}")
def get_family(family_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    fam = db.get(PatentFamily, family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Family {family_id} not found")
    apps = (
        db.execute(
            select(PatentApplication)
            .where(PatentApplication.family_id == family_id, PatentApplication.deleted_at.is_(None))
            .order_by(PatentApplication.filing_date.asc().nullslast(), PatentApplication.id.asc())
        )
        .scalars()
        .all()
    )
    return {
        "family": PatentFamilyOut.model_validate(fam).model_dump(),
        "applications": [PatentApplicationOut.model_validate(a).model_dump() for a in apps],
    }


@router.patch("/families/{family_id}", response_model=PatentFamilyOut)
def update_family(family_id: int, payload: PatentFamilyUpdate, db: Session = Depends(get_db)) -> PatentFamily:
    fam = db.get(PatentFamily, family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Family {family_id} not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(fam, k, v)
    db.commit()
    db.refresh(fam)
    return fam


@router.get("/families/{family_id}/lineage")
def get_family_lineage(family_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    fam = db.get(PatentFamily, family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Family {family_id} not found")

    apps = (
        db.execute(
            select(PatentApplication)
            .where(PatentApplication.family_id == family_id, PatentApplication.deleted_at.is_(None))
            .order_by(PatentApplication.filing_date.asc().nullslast(), PatentApplication.id.asc())
        )
        .scalars()
        .all()
    )
    app_ids = [a.id for a in apps]
    rels: list[ApplicationRelationship] = []
    if app_ids:
        rels = list(
            db.execute(
                select(ApplicationRelationship).where(
                    ApplicationRelationship.parent_application_id.in_(app_ids)
                    | ApplicationRelationship.child_application_id.in_(app_ids)
                )
            )
            .scalars()
            .all()
        )

    return {
        "family": PatentFamilyOut.model_validate(fam).model_dump(),
        "nodes": [PatentApplicationOut.model_validate(a).model_dump() for a in apps],
        "edges": [RelationshipOut.model_validate(r).model_dump() for r in rels],
    }


# --- Patent Applications ---
@router.get("/applications")
def list_applications(
    family_id: int | None = Query(default=None),
    jurisdiction_code: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = (
        select(PatentApplication, PatentFamily.internal_ref, PatentFamily.short_name)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(PatentApplication.deleted_at.is_(None), PatentFamily.deleted_at.is_(None))
        .order_by(PatentFamily.internal_ref.asc(), PatentApplication.id.asc())
    )
    if family_id is not None:
        stmt = stmt.where(PatentApplication.family_id == family_id)
    if jurisdiction_code:
        stmt = stmt.where(PatentApplication.jurisdiction_code == jurisdiction_code)
    if status:
        stmt = stmt.where(PatentApplication.status == status)

    rows = db.execute(stmt).all()
    results: list[dict[str, Any]] = []
    for app, fam_ref, fam_short in rows:
        if q:
            ql = q.lower()
            hay = " ".join(
                filter(
                    None,
                    [
                        fam_ref,
                        fam_short,
                        app.jurisdiction_code,
                        app.application_number,
                        app.publication_number,
                        app.patent_number,
                        app.title,
                    ],
                )
            ).lower()
            if ql not in hay:
                continue
        d = PatentApplicationOut.model_validate(app).model_dump()
        d["family_internal_ref"] = fam_ref
        d["family_short_name"] = fam_short
        results.append(d)
    return results


@router.post("/applications", response_model=PatentApplicationOut, status_code=201)
def create_application(payload: PatentApplicationCreate, db: Session = Depends(get_db)) -> PatentApplication:
    fam = db.get(PatentFamily, payload.family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Family {payload.family_id} not found")
    jur = db.get(Jurisdiction, payload.jurisdiction_code)
    if not jur:
        raise HTTPException(status_code=404, detail=f"Jurisdiction '{payload.jurisdiction_code}' not found")

    app = PatentApplication(**payload.model_dump())
    db.add(app)
    db.flush()
    db.add(
        AuditLog(
            action="application_created",
            entity_type="patent_application",
            entity_id=str(app.id),
            detail_json=json.dumps(
                {
                    "family_id": app.family_id,
                    "jurisdiction_code": app.jurisdiction_code,
                    "application_number": app.application_number,
                }
            ),
        )
    )
    db.commit()
    db.refresh(app)
    return app


@router.get("/applications/{application_id}")
def get_application_detail(application_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    app = db.get(PatentApplication, application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {application_id} not found")
    fam = db.get(PatentFamily, app.family_id)

    # Relationships
    parent_rels = db.execute(
        select(ApplicationRelationship, PatentApplication)
        .join(PatentApplication, ApplicationRelationship.parent_application_id == PatentApplication.id)
        .where(ApplicationRelationship.child_application_id == application_id)
    ).all()
    child_rels = db.execute(
        select(ApplicationRelationship, PatentApplication)
        .join(PatentApplication, ApplicationRelationship.child_application_id == PatentApplication.id)
        .where(ApplicationRelationship.parent_application_id == application_id)
    ).all()

    events = (
        db.execute(
            select(ProsecutionEvent)
            .where(ProsecutionEvent.application_id == application_id)
            .order_by(ProsecutionEvent.event_date.desc(), ProsecutionEvent.id.desc())
        )
        .scalars()
        .all()
    )

    inventors = db.execute(
        select(ApplicationInventor, Person)
        .join(Person, ApplicationInventor.person_id == Person.id)
        .where(ApplicationInventor.application_id == application_id)
        .order_by(ApplicationInventor.is_current.desc(), ApplicationInventor.inventor_order.asc())
    ).all()

    applicants = db.execute(
        select(ApplicationApplicant, LegalEntity)
        .join(LegalEntity, ApplicationApplicant.legal_entity_id == LegalEntity.id)
        .where(ApplicationApplicant.application_id == application_id)
        .order_by(
            ApplicationApplicant.is_current.desc(),
            ApplicationApplicant.effective_from.desc().nullslast(),
            ApplicationApplicant.id.desc(),
        )
    ).all()

    ownerships = db.execute(
        select(ApplicationOwnership, LegalEntity)
        .join(LegalEntity, ApplicationOwnership.legal_entity_id == LegalEntity.id)
        .where(ApplicationOwnership.application_id == application_id)
        .order_by(
            ApplicationOwnership.is_current.desc(),
            ApplicationOwnership.effective_from.desc(),
            ApplicationOwnership.id.desc(),
        )
    ).all()

    attorneys = db.execute(
        select(ApplicationAttorney, Attorney, LawFirm)
        .join(Attorney, ApplicationAttorney.attorney_id == Attorney.id)
        .join(LawFirm, ApplicationAttorney.law_firm_id == LawFirm.id)
        .where(ApplicationAttorney.application_id == application_id)
        .order_by(
            ApplicationAttorney.is_current.desc(),
            ApplicationAttorney.is_primary.desc(),
            ApplicationAttorney.effective_from.desc().nullslast(),
            ApplicationAttorney.id.desc(),
        )
    ).all()

    deadlines = (
        db.execute(
            select(Deadline)
            .where(Deadline.application_id == application_id)
            .order_by(Deadline.due_date.asc(), Deadline.id.asc())
        )
        .scalars()
        .all()
    )
    dl_rule_ids = {dl.rule_id for dl in deadlines if dl.rule_id is not None}
    dl_rule_map = (
        {r.id: r for r in db.execute(select(DeadlineRule).where(DeadlineRule.id.in_(dl_rule_ids))).scalars().all()}
        if dl_rule_ids
        else {}
    )

    docs = db.execute(
        select(Document, DocumentLink)
        .join(DocumentLink, DocumentLink.document_id == Document.id)
        .where(DocumentLink.entity_type == "patent_application", DocumentLink.entity_id == application_id)
        .order_by(Document.uploaded_at.desc())
    ).all()

    return {
        "application": PatentApplicationOut.model_validate(app).model_dump(),
        "family": PatentFamilyOut.model_validate(fam).model_dump() if fam else None,
        "parents": [
            {
                "relationship": RelationshipOut.model_validate(rel).model_dump(),
                "application": PatentApplicationOut.model_validate(parent_app).model_dump(),
            }
            for rel, parent_app in parent_rels
        ],
        "children": [
            {
                "relationship": RelationshipOut.model_validate(rel).model_dump(),
                "application": PatentApplicationOut.model_validate(child_app).model_dump(),
            }
            for rel, child_app in child_rels
        ],
        "prosecution_events": [ProsecutionEventOut.model_validate(ev).model_dump() for ev in events],
        "inventors": [
            {
                "id": link.id,
                "person_id": person.id,
                "full_name": person.full_name,
                "affiliation": person.affiliation,
                "country": person.country,
                "inventor_order": link.inventor_order,
                "effective_from": link.effective_from,
                "effective_to": link.effective_to,
                "is_current": link.is_current,
                "notes": link.notes,
            }
            for link, person in inventors
        ],
        "applicants": [
            {
                "id": link.id,
                "legal_entity_id": ent.id,
                "entity_name": ent.name,
                "entity_type": ent.entity_type,
                "jurisdiction_scope": link.jurisdiction_scope,
                "effective_from": link.effective_from,
                "effective_to": link.effective_to,
                "is_current": link.is_current,
                "notes": link.notes,
            }
            for link, ent in applicants
        ],
        "ownerships": [
            {
                "id": own.id,
                "legal_entity_id": ent.id,
                "owner_name": ent.name,
                "entity_type": ent.entity_type,
                "ownership_share_pct": float(own.ownership_share_pct),
                "transfer_type": own.transfer_type,
                "effective_from": own.effective_from,
                "effective_to": own.effective_to,
                "is_current": own.is_current,
                "recorded_date": own.recorded_date,
                "recordation_ref": own.recordation_ref,
                "notes": own.notes,
            }
            for own, ent in ownerships
        ],
        "attorneys": [
            {
                "id": link.id,
                "attorney_id": att.id,
                "attorney_name": att.full_name,
                "attorney_email": att.email,
                "law_firm_id": firm.id,
                "law_firm_name": firm.name,
                "role": link.role,
                "attorney_docket_number": link.attorney_docket_number,
                "is_primary": link.is_primary,
                "effective_from": link.effective_from,
                "effective_to": link.effective_to,
                "is_current": link.is_current,
                "notes": link.notes,
            }
            for link, att, firm in attorneys
        ],
        "deadlines": [
            enrich_deadline_dict(
                {
                    "id": dl.id,
                    "application_id": dl.application_id,
                    "prosecution_event_id": dl.prosecution_event_id,
                    "rule_id": dl.rule_id,
                    "title": dl.title,
                    "classification": dl.classification,
                    "due_date": dl.due_date.isoformat(),
                    "final_extended_date": dl.final_extended_date.isoformat() if dl.final_extended_date else None,
                    "status": dl.status,
                    "source_type": dl.source_type,
                    "verification_status": dl.verification_status,
                    "verified_at": dl.verified_at.isoformat() if dl.verified_at else None,
                    "reminder_days_json": dl.reminder_days_json,
                    "notes": dl.notes,
                },
                dl,
                dl_rule_map.get(dl.rule_id) if dl.rule_id else None,
            )
            for dl in deadlines
        ],
        "financial_summary": get_application_financial_summary(db, application_id),
        "linked_documents": [
            {
                "id": doc.id,
                "document_type": doc.document_type,
                "title": doc.title,
                "original_filename": doc.original_filename,
                "vault_relative_path": doc.vault_relative_path,
                "file_size_bytes": doc.file_size_bytes,
                "sha256_hash": doc.sha256_hash,
                "version_number": doc.version_number,
                "is_latest_version": doc.is_latest_version,
                "page_count": doc.page_count,
                "ocr_applied": doc.ocr_applied,
                "extraction_method": doc.extraction_method,
                "link_role": dlink.link_role,
                "uploaded_at": doc.uploaded_at,
            }
            for doc, dlink in docs
        ],
    }


@router.patch("/applications/{application_id}", response_model=PatentApplicationOut)
def update_application(
    application_id: int, payload: PatentApplicationUpdate, db: Session = Depends(get_db)
) -> PatentApplication:
    app = db.get(PatentApplication, application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {application_id} not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(app, k, v)
    db.commit()
    db.refresh(app)
    return app


# --- Relationships (Multi-Priority, PCT, Continuations, Divisionals) ---
@router.post("/relationships", response_model=RelationshipOut, status_code=201)
def create_relationship(payload: RelationshipCreate, db: Session = Depends(get_db)) -> ApplicationRelationship:
    if payload.parent_application_id == payload.child_application_id:
        raise HTTPException(status_code=400, detail="An application cannot link to itself.")
    parent = db.get(PatentApplication, payload.parent_application_id)
    child = db.get(PatentApplication, payload.child_application_id)
    if not parent or not child:
        raise HTTPException(status_code=404, detail="Parent or child application not found")
    rel = ApplicationRelationship(**payload.model_dump())
    db.add(rel)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This relationship already exists.") from exc
    db.refresh(rel)
    return rel


@router.delete("/relationships/{relationship_id}", status_code=204)
def delete_relationship(relationship_id: int, db: Session = Depends(get_db)) -> None:
    rel = db.get(ApplicationRelationship, relationship_id)
    if not rel:
        raise HTTPException(status_code=404, detail=f"Relationship {relationship_id} not found")
    db.delete(rel)
    db.commit()


# --- Prosecution Events ---
@router.post("/applications/{application_id}/events", response_model=ProsecutionEventOut, status_code=201)
def create_prosecution_event(
    application_id: int, payload: ProsecutionEventCreate, db: Session = Depends(get_db)
) -> ProsecutionEvent:
    app = db.get(PatentApplication, application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {application_id} not found")
    ev = ProsecutionEvent(application_id=application_id, **payload.model_dump())
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


@router.delete("/applications/{application_id}/events/{event_id}", status_code=204)
def delete_prosecution_event(application_id: int, event_id: int, db: Session = Depends(get_db)) -> None:
    ev = db.get(ProsecutionEvent, event_id)
    if not ev or ev.application_id != application_id:
        raise HTTPException(status_code=404, detail="Prosecution event not found")
    db.delete(ev)
    db.commit()


# --- Historical Parties (Inventors, Applicants, Ownerships, Attorneys) ---
@router.post("/applications/{application_id}/inventors", status_code=201)
def add_application_inventor(
    application_id: int, payload: AddInventorRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    row = add_inventor_to_application(db, application_id, **payload.model_dump())
    return {"id": row.id, "application_id": row.application_id, "person_id": row.person_id}


@router.post("/applications/{application_id}/applicants", status_code=201)
def add_application_applicant(
    application_id: int, payload: AddApplicantRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    row = add_applicant_to_application(db, application_id, **payload.model_dump())
    return {"id": row.id, "application_id": row.application_id, "legal_entity_id": row.legal_entity_id}


@router.post("/applications/{application_id}/ownerships/transfer", status_code=201)
def transfer_application_ownership(
    application_id: int, payload: OwnershipTransferRequest, db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = transfer_ownership(
        db=db,
        application_id=application_id,
        effective_date=payload.effective_date,
        transfer_type=payload.transfer_type,
        new_owners=[o.model_dump() for o in payload.new_owners],
        close_previous_current=payload.close_previous_current,
        notes=payload.notes,
    )
    return [
        {
            "id": r.id,
            "legal_entity_id": r.legal_entity_id,
            "ownership_share_pct": float(r.ownership_share_pct),
            "effective_from": r.effective_from.isoformat(),
            "is_current": r.is_current,
        }
        for r in rows
    ]


@router.post("/applications/{application_id}/attorneys/assign", status_code=201)
def assign_application_attorney(
    application_id: int, payload: AssignAttorneyRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    row = assign_attorney_to_application(db, application_id, **payload.model_dump())
    return {
        "id": row.id,
        "application_id": row.application_id,
        "attorney_id": row.attorney_id,
        "law_firm_id": row.law_firm_id,
        "role": row.role,
        "is_current": row.is_current,
    }


@router.post("/applications/{application_id}/attorneys/{assignment_id}/end")
def end_application_attorney_endpoint(
    application_id: int,
    assignment_id: int,
    payload: EndAttorneyAssignmentRequest | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = end_attorney_assignment(
        db=db,
        application_id=application_id,
        assignment_id=assignment_id,
        effective_to=payload.effective_to if payload else None,
        notes=payload.notes if payload else None,
    )
    return {
        "id": row.id,
        "application_id": row.application_id,
        "attorney_id": row.attorney_id,
        "law_firm_id": row.law_firm_id,
        "role": row.role,
        "effective_to": row.effective_to.isoformat() if row.effective_to else None,
        "is_current": row.is_current,
    }
