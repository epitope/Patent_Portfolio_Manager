from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.documents_system import AuditLog
from app.models.parties import ApplicationAttorney, Attorney, LawFirm, LegalEntity, Person
from app.models.portfolio import PatentApplication, PatentFamily
from app.schemas.domain import (
    AttorneyCreate,
    AttorneyOut,
    AttorneyUpdate,
    LawFirmCreate,
    LawFirmOut,
    LawFirmUpdate,
    LegalEntityCreate,
    LegalEntityOut,
    LegalEntityUpdate,
    PersonCreate,
    PersonOut,
    PersonUpdate,
)

router = APIRouter(tags=["directory"])


def _build_representation_maps(
    db: Session,
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, list[dict[str, Any]]]]:
    rows = db.execute(
        select(ApplicationAttorney, Attorney, LawFirm, PatentApplication, PatentFamily)
        .join(Attorney, ApplicationAttorney.attorney_id == Attorney.id)
        .join(LawFirm, ApplicationAttorney.law_firm_id == LawFirm.id)
        .join(PatentApplication, ApplicationAttorney.application_id == PatentApplication.id)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(PatentApplication.deleted_at.is_(None), PatentFamily.deleted_at.is_(None))
        .order_by(
            ApplicationAttorney.is_current.desc(),
            ApplicationAttorney.effective_from.desc().nullslast(),
            ApplicationAttorney.id.desc(),
        )
    ).all()

    by_firm: dict[int, list[dict[str, Any]]] = {}
    by_attorney: dict[int, list[dict[str, Any]]] = {}

    for link, att, firm, app, fam in rows:
        item = {
            "assignment_id": link.id,
            "application_id": app.id,
            "family_id": fam.id,
            "family_internal_ref": fam.internal_ref,
            "jurisdiction_code": app.jurisdiction_code,
            "application_number": app.application_number,
            "attorney_id": att.id,
            "attorney_name": att.full_name,
            "law_firm_id": firm.id,
            "law_firm_name": firm.name,
            "role": link.role,
            "attorney_docket_number": link.attorney_docket_number,
            "effective_from": link.effective_from.isoformat() if link.effective_from else None,
            "effective_to": link.effective_to.isoformat() if link.effective_to else None,
            "is_current": link.is_current,
            "is_primary": link.is_primary,
            "notes": link.notes,
        }
        by_firm.setdefault(firm.id, []).append(item)
        by_attorney.setdefault(att.id, []).append(item)

    return by_firm, by_attorney


@router.get("/law-firms")
def list_law_firms(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    firms = list(db.execute(select(LawFirm).order_by(LawFirm.name.asc())).scalars().all())
    atts = list(db.execute(select(Attorney)).scalars().all())
    att_counts: dict[int, int] = {}
    for a in atts:
        att_counts[a.law_firm_id] = att_counts.get(a.law_firm_id, 0) + 1
    by_firm, _ = _build_representation_maps(db)

    out: list[dict[str, Any]] = []
    for f in firms:
        reps = by_firm.get(f.id, [])
        base = LawFirmOut.model_validate(f).model_dump()
        base["attorney_count"] = att_counts.get(f.id, 0)
        base["active_representations"] = [r for r in reps if r["is_current"]]
        base["historical_representations"] = [r for r in reps if not r["is_current"]]
        out.append(base)
    return out


@router.post("/law-firms", response_model=LawFirmOut, status_code=201)
def create_law_firm(payload: LawFirmCreate, db: Session = Depends(get_db)) -> LawFirm:
    row = LawFirm(**payload.model_dump())
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            action="law_firm_created",
            entity_type="law_firm",
            entity_id=str(row.id),
            detail_json=json.dumps({"name": row.name}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.patch("/law-firms/{firm_id}", response_model=LawFirmOut)
def update_law_firm(firm_id: int, payload: LawFirmUpdate, db: Session = Depends(get_db)) -> LawFirm:
    row = db.get(LawFirm, firm_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Law firm {firm_id} not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(row, k, v)
    db.add(
        AuditLog(
            action="law_firm_updated",
            entity_type="law_firm",
            entity_id=str(row.id),
            detail_json=json.dumps({k: str(v) for k, v in updates.items()}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.get("/attorneys")
def list_attorneys(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Attorney, LawFirm)
        .join(LawFirm, Attorney.law_firm_id == LawFirm.id)
        .order_by(LawFirm.name.asc(), Attorney.full_name.asc())
    ).all()
    _, by_attorney = _build_representation_maps(db)

    out: list[dict[str, Any]] = []
    for att, firm in rows:
        reps = by_attorney.get(att.id, [])
        item = AttorneyOut.model_validate(att).model_dump()
        item["law_firm_name"] = firm.name
        item["active_representations"] = [r for r in reps if r["is_current"]]
        item["historical_representations"] = [r for r in reps if not r["is_current"]]
        out.append(item)
    return out


@router.post("/attorneys", response_model=AttorneyOut, status_code=201)
def create_attorney(payload: AttorneyCreate, db: Session = Depends(get_db)) -> Attorney:
    if not db.get(LawFirm, payload.law_firm_id):
        raise HTTPException(status_code=404, detail=f"Law firm {payload.law_firm_id} not found")
    row = Attorney(**payload.model_dump())
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            action="attorney_created",
            entity_type="attorney",
            entity_id=str(row.id),
            detail_json=json.dumps({"full_name": row.full_name, "law_firm_id": row.law_firm_id}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.patch("/attorneys/{attorney_id}", response_model=AttorneyOut)
def update_attorney(attorney_id: int, payload: AttorneyUpdate, db: Session = Depends(get_db)) -> Attorney:
    row = db.get(Attorney, attorney_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Attorney {attorney_id} not found")
    updates = payload.model_dump(exclude_unset=True)
    if "law_firm_id" in updates and updates["law_firm_id"] is not None:
        if not db.get(LawFirm, updates["law_firm_id"]):
            raise HTTPException(status_code=404, detail=f"Law firm {updates['law_firm_id']} not found")
    for k, v in updates.items():
        setattr(row, k, v)
    db.add(
        AuditLog(
            action="attorney_updated",
            entity_type="attorney",
            entity_id=str(row.id),
            detail_json=json.dumps({k: str(v) for k, v in updates.items()}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.get("/people", response_model=list[PersonOut])
def list_people(db: Session = Depends(get_db)) -> list[Person]:
    return list(db.execute(select(Person).order_by(Person.full_name.asc())).scalars().all())


@router.post("/people", response_model=PersonOut, status_code=201)
def create_person(payload: PersonCreate, db: Session = Depends(get_db)) -> Person:
    row = Person(**payload.model_dump())
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            action="person_created",
            entity_type="person",
            entity_id=str(row.id),
            detail_json=json.dumps({"full_name": row.full_name}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.patch("/people/{person_id}", response_model=PersonOut)
def update_person(person_id: int, payload: PersonUpdate, db: Session = Depends(get_db)) -> Person:
    row = db.get(Person, person_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Person {person_id} not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(row, k, v)
    db.add(
        AuditLog(
            action="person_updated",
            entity_type="person",
            entity_id=str(row.id),
            detail_json=json.dumps({k: str(v) for k, v in updates.items()}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.get("/legal-entities", response_model=list[LegalEntityOut])
def list_legal_entities(db: Session = Depends(get_db)) -> list[LegalEntity]:
    return list(db.execute(select(LegalEntity).order_by(LegalEntity.name.asc())).scalars().all())


@router.post("/legal-entities", response_model=LegalEntityOut, status_code=201)
def create_legal_entity(payload: LegalEntityCreate, db: Session = Depends(get_db)) -> LegalEntity:
    row = LegalEntity(**payload.model_dump())
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            action="legal_entity_created",
            entity_type="legal_entity",
            entity_id=str(row.id),
            detail_json=json.dumps({"name": row.name}),
        )
    )
    db.commit()
    db.refresh(row)
    return row


@router.patch("/legal-entities/{entity_id}", response_model=LegalEntityOut)
def update_legal_entity(
    entity_id: int, payload: LegalEntityUpdate, db: Session = Depends(get_db)
) -> LegalEntity:
    row = db.get(LegalEntity, entity_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Legal entity {entity_id} not found")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(row, k, v)
    db.add(
        AuditLog(
            action="legal_entity_updated",
            entity_type="legal_entity",
            entity_id=str(row.id),
            detail_json=json.dumps({k: str(v) for k, v in updates.items()}),
        )
    )
    db.commit()
    db.refresh(row)
    return row
