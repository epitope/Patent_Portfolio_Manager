from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.documents_system import AuditLog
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
from app.models.portfolio import PatentApplication


def _ensure_app(db: Session, application_id: int) -> PatentApplication:
    app = db.get(PatentApplication, application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {application_id} not found")
    return app


def add_inventor_to_application(
    db: Session,
    application_id: int,
    person_id: int,
    inventor_order: int = 1,
    effective_from: date | None = None,
    notes: str | None = None,
) -> ApplicationInventor:
    _ensure_app(db, application_id)
    if not db.get(Person, person_id):
        raise HTTPException(status_code=404, detail=f"Person {person_id} not found")

    row = ApplicationInventor(
        application_id=application_id,
        person_id=person_id,
        inventor_order=inventor_order,
        effective_from=effective_from,
        is_current=True,
        notes=notes,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_applicant_to_application(
    db: Session,
    application_id: int,
    legal_entity_id: int,
    jurisdiction_scope: str | None = None,
    effective_from: date | None = None,
    replace_existing_current: bool = False,
    notes: str | None = None,
) -> ApplicationApplicant:
    _ensure_app(db, application_id)
    if not db.get(LegalEntity, legal_entity_id):
        raise HTTPException(status_code=404, detail=f"Legal entity {legal_entity_id} not found")

    eff = effective_from or date.today()
    if replace_existing_current:
        current_rows = (
            db.execute(
                select(ApplicationApplicant).where(
                    ApplicationApplicant.application_id == application_id,
                    ApplicationApplicant.is_current.is_(True),
                )
            )
            .scalars()
            .all()
        )
        for cur in current_rows:
            cur.is_current = False
            cur.effective_to = eff - timedelta(days=1)

    row = ApplicationApplicant(
        application_id=application_id,
        legal_entity_id=legal_entity_id,
        jurisdiction_scope=jurisdiction_scope,
        effective_from=eff,
        is_current=True,
        notes=notes,
    )
    db.add(row)
    db.add(
        AuditLog(
            action="applicant_updated",
            entity_type="patent_application",
            entity_id=str(application_id),
            detail_json=json.dumps(
                {
                    "legal_entity_id": legal_entity_id,
                    "replace_existing_current": replace_existing_current,
                    "effective_from": eff.isoformat(),
                }
            ),
        )
    )
    db.commit()
    db.refresh(row)
    return row


def transfer_ownership(
    db: Session,
    application_id: int,
    effective_date: date,
    transfer_type: str,
    new_owners: list[dict[str, Any]],
    close_previous_current: bool = True,
    notes: str | None = None,
) -> list[ApplicationOwnership]:
    """
    Record an ownership assignment or change over time while strictly preserving
    all historical ownership records (never overwriting previous rows).
    """
    _ensure_app(db, application_id)
    total_pct = sum(Decimal(str(o["ownership_share_pct"])) for o in new_owners)
    if total_pct > Decimal("100.00"):
        raise HTTPException(
            status_code=400,
            detail=f"Total ownership percentage across new owners ({total_pct}%) exceeds 100%.",
        )

    for slice_item in new_owners:
        if not db.get(LegalEntity, slice_item["legal_entity_id"]):
            raise HTTPException(
                status_code=404,
                detail=f"Legal entity {slice_item['legal_entity_id']} not found",
            )

    if close_previous_current:
        prior_rows = (
            db.execute(
                select(ApplicationOwnership).where(
                    ApplicationOwnership.application_id == application_id,
                    ApplicationOwnership.is_current.is_(True),
                )
            )
            .scalars()
            .all()
        )
        for prior in prior_rows:
            prior.is_current = False
            prior.effective_to = (
                effective_date - timedelta(days=1)
                if effective_date > prior.effective_from
                else effective_date
            )

    created: list[ApplicationOwnership] = []
    for slice_item in new_owners:
        rec = ApplicationOwnership(
            application_id=application_id,
            legal_entity_id=slice_item["legal_entity_id"],
            ownership_share_pct=Decimal(str(slice_item["ownership_share_pct"])),
            transfer_type=transfer_type,
            effective_from=effective_date,
            is_current=True,
            recorded_date=slice_item.get("recorded_date"),
            recordation_ref=slice_item.get("recordation_ref"),
            notes=slice_item.get("notes") or notes,
        )
        db.add(rec)
        created.append(rec)

    db.add(
        AuditLog(
            action="ownership_transferred",
            entity_type="patent_application",
            entity_id=str(application_id),
            detail_json=json.dumps(
                {
                    "effective_date": effective_date.isoformat(),
                    "transfer_type": transfer_type,
                    "new_owner_count": len(new_owners),
                }
            ),
        )
    )
    db.commit()
    for rec in created:
        db.refresh(rec)
    return created


def assign_attorney_to_application(
    db: Session,
    application_id: int,
    attorney_id: int,
    law_firm_id: int | None = None,
    role: str = "lead_counsel",
    attorney_docket_number: str | None = None,
    is_primary: bool = False,
    effective_from: date | None = None,
    replace_current_for_role: bool = False,
    notes: str | None = None,
) -> ApplicationAttorney:
    _ensure_app(db, application_id)
    att = db.get(Attorney, attorney_id)
    if not att:
        raise HTTPException(status_code=404, detail=f"Attorney {attorney_id} not found")
    firm_id = law_firm_id or att.law_firm_id
    if not db.get(LawFirm, firm_id):
        raise HTTPException(status_code=404, detail=f"Law firm {firm_id} not found")

    eff = effective_from or date.today()
    if replace_current_for_role:
        prior_rows = (
            db.execute(
                select(ApplicationAttorney).where(
                    ApplicationAttorney.application_id == application_id,
                    ApplicationAttorney.role == role,
                    ApplicationAttorney.is_current.is_(True),
                )
            )
            .scalars()
            .all()
        )
        for prior in prior_rows:
            prior.is_current = False
            prior.is_primary = False
            prior.effective_to = (
                eff - timedelta(days=1)
                if (prior.effective_from is None or eff > prior.effective_from)
                else eff
            )

    rec = ApplicationAttorney(
        application_id=application_id,
        attorney_id=attorney_id,
        law_firm_id=firm_id,
        role=role,
        attorney_docket_number=attorney_docket_number,
        is_primary=is_primary,
        effective_from=eff,
        is_current=True,
        notes=notes,
    )
    db.add(rec)
    db.add(
        AuditLog(
            action="counsel_assigned",
            entity_type="patent_application",
            entity_id=str(application_id),
            detail_json=json.dumps(
                {
                    "attorney_id": attorney_id,
                    "law_firm_id": firm_id,
                    "role": role,
                    "replace_current_for_role": replace_current_for_role,
                }
            ),
        )
    )
    db.commit()
    db.refresh(rec)
    return rec


def end_attorney_assignment(
    db: Session,
    application_id: int,
    assignment_id: int,
    effective_to: date | None = None,
    notes: str | None = None,
) -> ApplicationAttorney:
    """
    Close an active attorney/law-firm representation record while strictly preserving
    its full historical entry on the application timeline.
    """
    _ensure_app(db, application_id)
    rec = db.get(ApplicationAttorney, assignment_id)
    if not rec or rec.application_id != application_id:
        raise HTTPException(status_code=404, detail=f"Counsel assignment {assignment_id} not found")

    end_date = effective_to or date.today()
    if rec.effective_from and end_date < rec.effective_from:
        end_date = rec.effective_from

    rec.is_current = False
    rec.is_primary = False
    rec.effective_to = end_date
    if notes and notes.strip():
        rec.notes = f"{rec.notes} | Ended: {notes.strip()}" if rec.notes else notes.strip()

    db.add(
        AuditLog(
            action="counsel_assignment_ended",
            entity_type="patent_application",
            entity_id=str(application_id),
            detail_json=json.dumps(
                {
                    "assignment_id": rec.id,
                    "attorney_id": rec.attorney_id,
                    "law_firm_id": rec.law_firm_id,
                    "role": rec.role,
                    "effective_to": end_date.isoformat(),
                }
            ),
        )
    )
    db.commit()
    db.refresh(rec)
    return rec
