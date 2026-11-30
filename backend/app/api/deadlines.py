from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.calendar import CalendarConnection, CalendarEventMapping
from app.models.deadlines import Deadline, DeadlineChangeLog, DeadlineRule
from app.models.documents_system import AuditLog
from app.models.portfolio import Jurisdiction, PatentApplication, PatentFamily
from app.schemas.domain import (
    DeadlineCancelRequest,
    DeadlineCompleteRequest,
    DeadlineCreate,
    DeadlineGenerateRequest,
    DeadlineManualEditRequest,
    DeadlineOut,
    DeadlineRuleCreate,
    DeadlineRuleOut,
    DeadlineRuleSupersedeRequest,
    DeadlineRuleUpdate,
    DeadlineRuleVerifyRequest,
)
from app.services.calendar_service import build_event_payloads_with_reason, get_or_create_connection
from app.services.deadline_engine import (
    cancel_deadline,
    complete_deadline,
    delete_deadline,
    enrich_deadline_dict,
    generate_provisional_deadlines,
    manual_unlock_and_update_deadline,
    normalize_reminder_days_json,
    preview_rule_deadlines,
    supersede_deadline_rule,
    update_deadline_rule,
    validate_traceable_legal_source,
    verify_deadline,
    verify_jurisdiction_rule,
)

router = APIRouter(tags=["deadlines"])


# --- Configurable Jurisdiction Deadline Rules Database ---
@router.get("/deadline-rules", response_model=list[DeadlineRuleOut])
def list_deadline_rules(
    jurisdiction_code: str | None = Query(default=None),
    include_historical: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[DeadlineRule]:
    stmt = select(DeadlineRule).order_by(
        DeadlineRule.jurisdiction_code.asc(),
        DeadlineRule.rule_code.asc(),
        DeadlineRule.effective_from.desc(),
    )
    if jurisdiction_code:
        stmt = stmt.where(DeadlineRule.jurisdiction_code == jurisdiction_code)
    if not include_historical:
        stmt = stmt.where(DeadlineRule.effective_to.is_(None), DeadlineRule.verification_status != "deprecated")
    return list(db.execute(stmt).scalars().all())


@router.post("/deadline-rules", response_model=DeadlineRuleOut, status_code=201)
def create_deadline_rule(payload: DeadlineRuleCreate, db: Session = Depends(get_db)) -> DeadlineRule:
    jur = db.get(Jurisdiction, payload.jurisdiction_code)
    if not jur:
        raise HTTPException(status_code=404, detail=f"Jurisdiction '{payload.jurisdiction_code}' not found")
    data = payload.model_dump()
    if data.get("verification_status") == "verified":
        validate_traceable_legal_source(
            data.get("legal_basis"),
            data.get("official_source"),
            data.get("official_source_url"),
        )
        data["verified_at"] = datetime.now(timezone.utc)
    rule = DeadlineRule(**data)
    db.add(rule)
    db.flush()
    db.add(
        AuditLog(
            action="deadline_rule_created",
            entity_type="deadline_rule",
            entity_id=str(rule.id),
            detail_json=json.dumps({"rule_code": rule.rule_code, "jurisdiction": rule.jurisdiction_code}),
        )
    )
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/deadline-rules/{rule_id}", response_model=DeadlineRuleOut)
def update_rule_endpoint(
    rule_id: int,
    payload: DeadlineRuleUpdate,
    db: Session = Depends(get_db),
) -> DeadlineRule:
    return update_deadline_rule(
        db=db,
        rule_id=rule_id,
        updates=payload.model_dump(exclude_unset=True),
    )


@router.post("/deadline-rules/{rule_id}/verify", response_model=DeadlineRuleOut)
def verify_deadline_rule(
    rule_id: int,
    payload: DeadlineRuleVerifyRequest | None = None,
    db: Session = Depends(get_db),
) -> DeadlineRule:
    return verify_jurisdiction_rule(
        db=db,
        rule_id=rule_id,
        legal_basis=payload.legal_basis if payload else None,
        official_source=payload.official_source if payload else None,
        official_source_url=payload.official_source_url if payload else None,
        verification_notes=payload.verification_notes if payload else None,
    )


@router.post("/deadline-rules/{rule_id}/supersede")
def supersede_rule_endpoint(
    rule_id: int, payload: DeadlineRuleSupersedeRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    old_rule, new_rule = supersede_deadline_rule(
        db=db,
        rule_id=rule_id,
        new_effective_from=payload.new_effective_from,
        payload=payload.model_dump(exclude={"new_effective_from"}),
    )
    return {
        "superseded_rule": DeadlineRuleOut.model_validate(old_rule).model_dump(),
        "new_rule": DeadlineRuleOut.model_validate(new_rule).model_dump(),
    }


# --- Deadlines ---
@router.get("/deadlines")
def list_deadlines(
    application_id: int | None = Query(default=None),
    jurisdiction_code: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    state: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    today = date.today()
    stmt = (
        select(Deadline, PatentApplication, PatentFamily)
        .join(PatentApplication, Deadline.application_id == PatentApplication.id)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(PatentApplication.deleted_at.is_(None), PatentFamily.deleted_at.is_(None))
        .order_by(Deadline.due_date.asc(), Deadline.id.asc())
    )
    if application_id is not None:
        stmt = stmt.where(Deadline.application_id == application_id)
    if jurisdiction_code:
        stmt = stmt.where(PatentApplication.jurisdiction_code == jurisdiction_code)
    if verification_status:
        stmt = stmt.where(Deadline.verification_status == verification_status)
    if classification:
        stmt = stmt.where(Deadline.classification == classification)
    if category == "statutory":
        stmt = stmt.where(Deadline.classification != "internal_reminder")
    elif category == "internal_reminder":
        stmt = stmt.where(Deadline.classification == "internal_reminder")
    if status:
        stmt = stmt.where(Deadline.status == status)
    if state == "overdue":
        stmt = stmt.where(Deadline.status == "upcoming", Deadline.due_date < today)
    elif state == "upcoming":
        stmt = stmt.where(Deadline.status == "upcoming", Deadline.due_date >= today)
    elif state == "completed":
        stmt = stmt.where(Deadline.status == "completed")

    rows = db.execute(stmt).all()
    rule_ids = {dl.rule_id for dl, _a, _f in rows if dl.rule_id is not None}
    rule_map = (
        {r.id: r for r in db.execute(select(DeadlineRule).where(DeadlineRule.id.in_(rule_ids))).scalars().all()}
        if rule_ids
        else {}
    )

    dl_ids = [dl.id for dl, _a, _f in rows]
    cal_conn = get_or_create_connection(db)
    mapping_by_dl: dict[int, list[CalendarEventMapping]] = {}
    if dl_ids:
        for mp in db.execute(
            select(CalendarEventMapping).where(
                CalendarEventMapping.deadline_id.in_(dl_ids),
                CalendarEventMapping.sync_status != "deleted",
            )
        ).scalars().all():
            if mp.deadline_id is not None:
                mapping_by_dl.setdefault(mp.deadline_id, []).append(mp)

    results: list[dict[str, Any]] = []
    for dl, app, fam in rows:
        item = DeadlineOut.model_validate(dl).model_dump()
        item["jurisdiction_code"] = app.jurisdiction_code
        item["application_number"] = app.application_number
        item["family_id"] = app.family_id
        item["family_internal_ref"] = fam.internal_ref
        enriched = enrich_deadline_dict(item, dl, rule_map.get(dl.rule_id) if dl.rule_id else None, today=today)
        dl_mappings = mapping_by_dl.get(dl.id, [])
        if any(m.sync_status == "error" for m in dl_mappings):
            gcal_state = "error"
        else:
            eligibility, _events, _reason = build_event_payloads_with_reason(
                dl, app, fam.internal_ref, fam.title, cal_conn
            )
            if eligibility == "blocked_privacy_check":
                gcal_state = "blocked_privacy_check"
            elif eligibility == "blocked_provisional":
                gcal_state = "blocked_provisional"
            elif not dl.gcal_sync_enabled:
                gcal_state = "pending_removal" if dl_mappings else "not_selected"
            elif dl.status != "upcoming":
                gcal_state = "pending_removal" if dl_mappings else "inactive"
            elif any(m.sync_status == "synced" for m in dl_mappings):
                gcal_state = "synced"
            else:
                gcal_state = "pending_sync"
        enriched["gcal_sync_status"] = gcal_state
        results.append(enriched)
    return results


@router.post("/deadlines", response_model=DeadlineOut, status_code=201)
def create_deadline(payload: DeadlineCreate, db: Session = Depends(get_db)) -> Deadline:
    app = db.get(PatentApplication, payload.application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {payload.application_id} not found")
    # Enforce rule: AI-extracted and rule-calculated deadlines MUST always begin as provisional
    if payload.source_type in ("ai_extracted", "rule_generated") and payload.verification_status != "provisional":
        raise HTTPException(
            status_code=400,
            detail="AI-generated and rule-calculated deadlines must always start as provisional until manually verified.",
        )
    data = payload.model_dump()
    data["reminder_days_json"] = normalize_reminder_days_json(data.get("reminder_days_json"))
    if data["verification_status"] == "verified":
        data["verified_at"] = datetime.now(timezone.utc)
    dl = Deadline(**data)
    db.add(dl)
    db.flush()
    db.add(
        DeadlineChangeLog(
            deadline_id=dl.id,
            change_source="user",
            field_name="created",
            old_value=None,
            new_value=f"{dl.verification_status} due {dl.due_date.isoformat()}",
            reason="Manual deadline entry",
        )
    )
    db.commit()
    db.refresh(dl)
    return dl


@router.post("/applications/{application_id}/deadlines/preview-rules")
def preview_application_rule_deadlines(
    application_id: int,
    include_pct_targets: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return preview_rule_deadlines(db, application_id, include_pct_targets=include_pct_targets)


@router.post("/applications/{application_id}/deadlines/generate", response_model=list[DeadlineOut])
def generate_application_rule_deadlines(
    application_id: int,
    payload: DeadlineGenerateRequest,
    db: Session = Depends(get_db),
) -> list[Deadline]:
    return generate_provisional_deadlines(
        db=db,
        application_id=application_id,
        rule_ids=payload.rule_ids,
        include_pct_targets=payload.include_pct_targets,
    )


@router.post("/deadlines/{deadline_id}/verify", response_model=DeadlineOut)
def verify_deadline_endpoint(deadline_id: int, db: Session = Depends(get_db)) -> Deadline:
    return verify_deadline(db, deadline_id)


@router.post("/deadlines/{deadline_id}/manual-edit", response_model=DeadlineOut)
def manual_edit_deadline_endpoint(
    deadline_id: int,
    payload: DeadlineManualEditRequest,
    db: Session = Depends(get_db),
) -> Deadline:
    return manual_unlock_and_update_deadline(
        db=db,
        deadline_id=deadline_id,
        updates=payload.model_dump(exclude={"reason"}, exclude_unset=True),
        reason=payload.reason,
    )


@router.post("/deadlines/{deadline_id}/complete", response_model=DeadlineOut)
def complete_deadline_endpoint(
    deadline_id: int,
    payload: DeadlineCompleteRequest,
    db: Session = Depends(get_db),
) -> Deadline:
    return complete_deadline(db, deadline_id, reason=payload.reason)


@router.post("/deadlines/{deadline_id}/cancel", response_model=DeadlineOut)
def cancel_deadline_endpoint(
    deadline_id: int,
    payload: DeadlineCancelRequest,
    db: Session = Depends(get_db),
) -> Deadline:
    return cancel_deadline(db, deadline_id, reason=payload.reason)


@router.delete("/deadlines/{deadline_id}")
def delete_deadline_endpoint(
    deadline_id: int,
    reason: str = Query(..., min_length=4, max_length=500),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_deadline(db, deadline_id, reason=reason)


@router.get("/deadlines/{deadline_id}/changelog")
def get_deadline_changelog(deadline_id: int, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    dl = db.get(Deadline, deadline_id)
    if not dl:
        raise HTTPException(status_code=404, detail=f"Deadline {deadline_id} not found")
    logs = (
        db.execute(
            select(DeadlineChangeLog)
            .where(DeadlineChangeLog.deadline_id == deadline_id)
            .order_by(DeadlineChangeLog.changed_at.desc(), DeadlineChangeLog.id.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": l.id,
            "changed_at": l.changed_at.isoformat(),
            "change_source": l.change_source,
            "field_name": l.field_name,
            "old_value": l.old_value,
            "new_value": l.new_value,
            "reason": l.reason,
        }
        for l in logs
    ]
