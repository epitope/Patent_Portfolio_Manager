from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.deadlines import (
    Deadline,
    DeadlineChangeLog,
    DeadlineRule,
    DeadlineUnlockToken,
)
from app.models.documents_system import AuditLog
from app.models.portfolio import ApplicationRelationship, PatentApplication, ProsecutionEvent


def parse_reminder_days(raw: str | None) -> list[int]:
    """
    Parse configured lead-time reminder days (e.g., '[90,60,30,7]' or '90, 60, 30, 7')
    into a validated, deduplicated descending integer list.
    """
    if raw is None or not str(raw).strip():
        return []
    text = str(raw).strip()
    items: list[Any]
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                raise ValueError("Reminder list must be a JSON array.")
            items = parsed
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid reminder schedule format: {exc}") from exc
    else:
        items = [seg.strip() for seg in text.split(",") if seg.strip()]

    cleaned: list[int] = []
    for item in items:
        try:
            val = int(item)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Invalid reminder day value: {item!r}") from exc
        if val < 1 or val > 730:
            raise HTTPException(
                status_code=400,
                detail=f"Reminder lead days must be between 1 and 730 (got {val}).",
            )
        if val not in cleaned:
            cleaned.append(val)
    return sorted(cleaned, reverse=True)


def normalize_reminder_days_json(raw: str | None) -> str:
    return json.dumps(parse_reminder_days(raw), separators=(",", ":"))


def build_deadline_rule_snapshot(rule: DeadlineRule | None) -> dict[str, Any] | None:
    if not rule:
        return None
    return {
        "id": rule.id,
        "rule_code": rule.rule_code,
        "name": rule.name,
        "jurisdiction_code": rule.jurisdiction_code,
        "period_value": rule.period_value,
        "period_unit": rule.period_unit,
        "effective_from": rule.effective_from.isoformat(),
        "effective_to": rule.effective_to.isoformat() if rule.effective_to else None,
        "is_historical": rule.effective_to is not None,
        "legal_basis": rule.legal_basis,
        "verification_status": rule.verification_status,
        "superseded_by_rule_id": rule.superseded_by_rule_id,
    }


def enrich_deadline_dict(
    base: dict[str, Any],
    dl: Deadline,
    rule: DeadlineRule | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    ref_today = today or date.today()
    days_remaining = (dl.due_date - ref_today).days
    is_overdue = dl.status == "upcoming" and dl.due_date < ref_today
    display_state = "overdue" if is_overdue else dl.status
    reminder_days = parse_reminder_days(dl.reminder_days_json)
    reminder_dates = [
        {
            "days_before": d,
            "date": (dl.due_date - timedelta(days=d)).isoformat(),
            "is_due_or_past": (dl.due_date - timedelta(days=d)) <= ref_today,
        }
        for d in reminder_days
    ]
    return {
        **base,
        "days_remaining": days_remaining,
        "is_overdue": is_overdue,
        "display_state": display_state,
        "is_statutory": dl.classification != "internal_reminder",
        "reminder_days": reminder_days,
        "reminder_dates": reminder_dates,
        "rule_snapshot": build_deadline_rule_snapshot(rule),
    }


def add_period(base_date: date, value: int, unit: str) -> date:
    if unit == "days":
        return base_date + timedelta(days=value)
    if unit == "months":
        return base_date + relativedelta(months=value)
    if unit == "years":
        return base_date + relativedelta(years=value)
    raise ValueError(f"Unsupported period unit: {unit}")


NON_FIRST_FILING_TYPES = frozenset({"continuation", "divisional", "cip", "national_phase"})


def is_first_filing(db: Session, app: PatentApplication) -> bool:
    """
    Return True only when an application represents an original first filing
    (not a continuation, divisional, CIP, national-phase entry, or later filing claiming priority).
    """
    app_type = (app.application_type or "").strip().lower()
    if app_type in NON_FIRST_FILING_TYPES:
        return False
    if app.filing_date is None:
        return False
    if app.effective_priority_date is not None and app.effective_priority_date < app.filing_date:
        return False
    has_parent = db.execute(
        select(ApplicationRelationship.id)
        .where(ApplicationRelationship.child_application_id == app.id)
        .limit(1)
    ).scalar_one_or_none()
    return has_parent is None


def find_applicable_rules(
    db: Session,
    jurisdiction_code: str,
    trigger_event_type: str,
    trigger_date: date,
    *,
    first_filing: bool = False,
) -> list[DeadlineRule]:
    """
    Query database-driven deadline rules active on `trigger_date`.
    No patent deadline periods are ever hardcoded in application logic.
    """
    if first_filing:
        scope_filter = or_(
            DeadlineRule.jurisdiction_code == jurisdiction_code,
            and_(
                DeadlineRule.deadline_type == "priority_filing",
                DeadlineRule.jurisdiction_code == "WIPO",
            ),
        )
    else:
        scope_filter = and_(
            DeadlineRule.jurisdiction_code == jurisdiction_code,
            DeadlineRule.deadline_type != "priority_filing",
        )

    stmt = (
        select(DeadlineRule)
        .where(
            scope_filter,
            DeadlineRule.trigger_event_type == trigger_event_type,
            DeadlineRule.verification_status != "deprecated",
            DeadlineRule.effective_from <= trigger_date,
            or_(DeadlineRule.effective_to.is_(None), DeadlineRule.effective_to >= trigger_date),
        )
        .order_by(DeadlineRule.effective_from.desc(), DeadlineRule.id.desc())
    )
    return list(db.execute(stmt).scalars().all())


def preview_rule_deadlines(
    db: Session,
    application_id: int,
    include_pct_targets: bool = True,
) -> list[dict[str, Any]]:
    """
    Evaluate all active/historical database rules against an application's dates and
    prosecution events, returning candidate provisional deadlines without writing them.
    """
    app = db.get(PatentApplication, application_id)
    if not app or app.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Application {application_id} not found")

    triggers: list[tuple[str, date, int | None, str]] = []
    if app.filing_date:
        triggers.append(("Filing", app.filing_date, None, app.jurisdiction_code))
    if app.effective_priority_date:
        triggers.append(("Priority Date", app.effective_priority_date, None, app.jurisdiction_code))
        if app.application_type == "pct" or app.jurisdiction_code == "WIPO":
            triggers.append(("PCT_PRIORITY_DATE", app.effective_priority_date, None, app.jurisdiction_code))
    if app.grant_date:
        triggers.append(("Grant", app.grant_date, None, app.jurisdiction_code))

    events = (
        db.execute(
            select(ProsecutionEvent)
            .where(ProsecutionEvent.application_id == application_id)
            .order_by(ProsecutionEvent.event_date.asc())
        )
        .scalars()
        .all()
    )
    for ev in events:
        tdate = ev.mail_date or ev.event_date
        triggers.append((ev.event_type, tdate, ev.id, app.jurisdiction_code))

    existing_deadlines = (
        db.execute(select(Deadline).where(Deadline.application_id == application_id)).scalars().all()
    )
    existing_keys = {
        (d.rule_id, d.prosecution_event_id, d.due_date)
        for d in existing_deadlines
        if d.rule_id is not None
    }

    candidates: list[dict[str, Any]] = []
    seen_preview_keys: set[tuple[int, int | None, date]] = set()
    app_is_first_filing = is_first_filing(db, app)

    for trig_type, trig_date, event_id, jcode in triggers:
        if trig_type == "PCT_PRIORITY_DATE" and include_pct_targets:
            # Evaluate PCT national-phase entry rules across configured jurisdictions in DB
            stmt = (
                select(DeadlineRule)
                .where(
                    DeadlineRule.trigger_event_type == "PCT_PRIORITY_DATE",
                    DeadlineRule.verification_status != "deprecated",
                    DeadlineRule.effective_from <= trig_date,
                    or_(DeadlineRule.effective_to.is_(None), DeadlineRule.effective_to >= trig_date),
                )
                .order_by(DeadlineRule.jurisdiction_code.asc())
            )
            matched_rules = list(db.execute(stmt).scalars().all())
        else:
            matched_rules = find_applicable_rules(
                db,
                jcode,
                trig_type,
                trig_date,
                first_filing=app_is_first_filing,
            )

        for rule in matched_rules:
            due = add_period(trig_date, rule.period_value, rule.period_unit)
            ext_due = (
                add_period(due, rule.extension_period_value, rule.extension_period_unit)
                if rule.extension_period_value is not None and rule.extension_period_unit
                else None
            )
            key = (rule.id, event_id, due)
            if key in seen_preview_keys:
                continue
            seen_preview_keys.add(key)
            candidates.append(
                {
                    "rule_id": rule.id,
                    "rule_code": rule.rule_code,
                    "rule_jurisdiction": rule.jurisdiction_code,
                    "rule_name": rule.name,
                    "rule_verification_status": rule.verification_status,
                    "legal_basis": rule.legal_basis,
                    "official_source": rule.official_source,
                    "trigger_event_type": trig_type,
                    "trigger_date": trig_date.isoformat(),
                    "prosecution_event_id": event_id,
                    "classification": "annuity" if rule.classification == "annuity" else (
                        "statutory_extendable"
                        if rule.classification == "statutory_extendable"
                        else "statutory_non_extendable"
                    ),
                    "suggested_title": f"[{rule.jurisdiction_code}] {rule.name}",
                    "due_date": due.isoformat(),
                    "final_extended_date": ext_due.isoformat() if ext_due else None,
                    "already_exists": key in existing_keys,
                }
            )
    return candidates


def generate_provisional_deadlines(
    db: Session,
    application_id: int,
    rule_ids: list[int] | None = None,
    include_pct_targets: bool = True,
) -> list[Deadline]:
    """
    Create provisional deadlines from database rules.
    NEVER overwrites or alters any existing verified deadline.
    """
    candidates = preview_rule_deadlines(db, application_id, include_pct_targets=include_pct_targets)
    created: list[Deadline] = []
    for item in candidates:
        if item["already_exists"]:
            continue
        if rule_ids is not None and item["rule_id"] not in rule_ids:
            continue
        dl = Deadline(
            application_id=application_id,
            prosecution_event_id=item["prosecution_event_id"],
            rule_id=item["rule_id"],
            title=item["suggested_title"],
            classification=item["classification"],
            due_date=date.fromisoformat(item["due_date"]),
            final_extended_date=(
                date.fromisoformat(item["final_extended_date"])
                if item["final_extended_date"]
                else None
            ),
            status="upcoming",
            source_type="rule_generated",
            verification_status="provisional",
            notes=f"Generated from DB rule {item['rule_code']} ({item['legal_basis']}); requires manual verification.",
        )
        db.add(dl)
        created.append(dl)

    db.flush()
    for dl in created:
        db.add(
            DeadlineChangeLog(
                deadline_id=dl.id,
                change_source="rule_engine",
                field_name="created",
                old_value=None,
                new_value=f"provisional due {dl.due_date.isoformat()}",
                reason="Generated as provisional from jurisdiction rule database",
            )
        )
    db.commit()
    for dl in created:
        db.refresh(dl)
    return created


def verify_deadline(db: Session, deadline_id: int) -> Deadline:
    dl = db.get(Deadline, deadline_id)
    if not dl:
        raise HTTPException(status_code=404, detail=f"Deadline {deadline_id} not found")
    if dl.verification_status == "verified":
        return dl

    old_status = dl.verification_status
    dl.verification_status = "verified"
    dl.verified_at = datetime.now(timezone.utc)
    db.add(
        DeadlineChangeLog(
            deadline_id=dl.id,
            change_source="user",
            field_name="verification_status",
            old_value=old_status,
            new_value="verified",
            reason="Manually verified by user",
        )
    )
    db.add(
        AuditLog(
            action="deadline_verified",
            entity_type="deadline",
            entity_id=str(dl.id),
            detail_json=json.dumps({"title": dl.title, "due_date": dl.due_date.isoformat()}),
        )
    )
    db.commit()
    db.refresh(dl)
    return dl


def manual_unlock_and_update_deadline(
    db: Session,
    deadline_id: int,
    updates: dict[str, Any],
    reason: str,
) -> Deadline:
    """
    Update a deadline. If the deadline is verified, this uses a transient
    single-transaction unlock token so SQLite triggers permit the explicit
    user-authorized edit while blocking any accidental/automated updates.
    """
    dl = db.get(Deadline, deadline_id)
    if not dl:
        raise HTTPException(status_code=404, detail=f"Deadline {deadline_id} not found")
    if not reason or len(reason.strip()) < 4:
        raise HTTPException(status_code=400, detail="An explicit reason (>= 4 characters) is required for manual deadline edits.")

    editable_fields = ("title", "classification", "due_date", "final_extended_date", "status", "reminder_days_json", "notes")
    normalized_updates = dict(updates)
    if "reminder_days_json" in normalized_updates and normalized_updates["reminder_days_json"] is not None:
        normalized_updates["reminder_days_json"] = normalize_reminder_days_json(
            normalized_updates["reminder_days_json"]
        )

    changes: list[tuple[str, str | None, str | None]] = []
    for field in editable_fields:
        if field in normalized_updates and normalized_updates[field] is not None:
            old_val = getattr(dl, field)
            new_val = normalized_updates[field]
            if old_val != new_val:
                changes.append(
                    (
                        field,
                        old_val.isoformat() if isinstance(old_val, date) else (str(old_val) if old_val is not None else None),
                        new_val.isoformat() if isinstance(new_val, date) else str(new_val),
                    )
                )

    if not changes:
        return dl

    was_verified = dl.verification_status == "verified"
    token: DeadlineUnlockToken | None = None
    if was_verified:
        token = DeadlineUnlockToken(deadline_id=dl.id, reason=reason.strip())
        db.add(token)
        db.flush()

    try:
        for field in editable_fields:
            if field in normalized_updates and normalized_updates[field] is not None:
                setattr(dl, field, normalized_updates[field])
        db.flush()

        for field_name, old_s, new_s in changes:
            db.add(
                DeadlineChangeLog(
                    deadline_id=dl.id,
                    change_source="user_unlocked_verified" if was_verified else "user",
                    field_name=field_name,
                    old_value=old_s,
                    new_value=new_s,
                    reason=reason.strip(),
                )
            )
        db.add(
            AuditLog(
                action="deadline_manual_edit",
                entity_type="deadline",
                entity_id=str(dl.id),
                detail_json=json.dumps({"was_verified": was_verified, "reason": reason.strip(), "fields": [c[0] for c in changes]}),
            )
        )
        db.flush()
    finally:
        if token is not None:
            db.delete(token)
            db.flush()

    db.commit()
    db.refresh(dl)
    return dl


def cancel_deadline(db: Session, deadline_id: int, reason: str = "Cancelled / waived by user") -> Deadline:
    return manual_unlock_and_update_deadline(
        db=db,
        deadline_id=deadline_id,
        updates={"status": "waived"},
        reason=reason,
    )


def delete_deadline(db: Session, deadline_id: int, reason: str) -> dict[str, Any]:
    """
    Safely delete a deadline while preserving verified-deadline protection (requires an
    explicit audit reason >= 4 chars and uses a transient DeadlineUnlockToken) and queuing
    any linked remote Google Calendar events for deletion on the next sync.
    """
    from app.models.calendar import CalendarEventMapping

    dl = db.get(Deadline, deadline_id)
    if not dl:
        raise HTTPException(status_code=404, detail=f"Deadline {deadline_id} not found")
    if not reason or len(reason.strip()) < 4:
        raise HTTPException(
            status_code=400,
            detail="An explicit reason (>= 4 characters) is required before deleting a deadline.",
        )

    reason_clean = reason.strip()
    was_verified = dl.verification_status == "verified"

    mappings = (
        db.execute(
            select(CalendarEventMapping).where(CalendarEventMapping.deadline_id == dl.id)
        )
        .scalars()
        .all()
    )
    queued_gcal_deletes = 0
    for mp in mappings:
        if mp.sync_status != "deleted":
            mp.sync_status = "pending_delete"
            queued_gcal_deletes += 1
        mp.deadline_id = None

    if not mappings and dl.gcal_event_id:
        db.add(
            CalendarEventMapping(
                deadline_id=None,
                calendar_id="primary",
                event_role="primary",
                gcal_event_id=dl.gcal_event_id,
                payload_hash=dl.gcal_sync_hash or "deleted",
                last_transmitted_summary=None,
                last_due_date=dl.due_date,
                sync_status="pending_delete",
            )
        )
        queued_gcal_deletes += 1

    token: DeadlineUnlockToken | None = None
    if was_verified:
        token = DeadlineUnlockToken(deadline_id=dl.id, reason=reason_clean)
        db.add(token)
        db.flush()

    db.add(
        AuditLog(
            action="deadline_deleted",
            entity_type="deadline",
            entity_id=str(deadline_id),
            detail_json=json.dumps(
                {
                    "application_id": dl.application_id,
                    "title": dl.title,
                    "due_date": dl.due_date.isoformat(),
                    "was_verified": was_verified,
                    "queued_gcal_deletes": queued_gcal_deletes,
                    "reason": reason_clean,
                }
            ),
        )
    )

    db.delete(dl)
    db.flush()
    if token is not None and token in db:
        # ON DELETE CASCADE removes the token in SQLite; expunge prevents stale SA delete.
        db.expunge(token)

    db.commit()
    return {
        "deleted_deadline_id": deadline_id,
        "was_verified": was_verified,
        "queued_gcal_deletes": queued_gcal_deletes,
    }


def complete_deadline(db: Session, deadline_id: int, reason: str = "Completed by user") -> Deadline:
    return manual_unlock_and_update_deadline(
        db=db,
        deadline_id=deadline_id,
        updates={"status": "completed"},
        reason=reason,
    )


PLACEHOLDER_TOKENS = {"tbd", "sample", "test", "none", "n/a", "unknown", "placeholder", "draft"}


def validate_traceable_legal_source(
    legal_basis: str | None,
    official_source: str | None,
    official_source_url: str | None,
) -> None:
    """
    Require a specific, non-placeholder legal basis, official publication/authority name,
    and an HTTP/HTTPS official source URL before any jurisdiction rule can be verified.
    """
    lb = (legal_basis or "").strip()
    src = (official_source or "").strip()
    url = (official_source_url or "").strip()

    if len(lb) < 5 or lb.lower() in PLACEHOLDER_TOKENS:
        raise HTTPException(
            status_code=400,
            detail="A specific legal basis (statute/rule citation, >= 5 characters) is required before verifying a rule.",
        )
    if len(src) < 5 or src.lower() in PLACEHOLDER_TOKENS or "sample draft" in src.lower():
        raise HTTPException(
            status_code=400,
            detail="A valid official patent office source name (>= 5 characters, non-sample) is required before verifying a rule.",
        )
    if not (url.lower().startswith("https://") or url.lower().startswith("http://")) or len(url) < 12:
        raise HTTPException(
            status_code=400,
            detail="A traceable official_source_url starting with https:// or http:// is required before marking a rule verified.",
        )


def supersede_deadline_rule(
    db: Session,
    rule_id: int,
    new_effective_from: date,
    payload: dict[str, Any],
) -> tuple[DeadlineRule, DeadlineRule]:
    """
    Create a new versioned rule superseding an existing historical rule.
    Sets effective_to = new_effective_from - 1 day on the old rule and preserves
    all historical data and all existing verified deadlines untouched.
    """
    old_rule = db.get(DeadlineRule, rule_id)
    if not old_rule:
        raise HTTPException(status_code=404, detail=f"Deadline rule {rule_id} not found")
    if new_effective_from <= old_rule.effective_from:
        raise HTTPException(
            status_code=400,
            detail=f"new_effective_from ({new_effective_from}) must be after existing effective_from ({old_rule.effective_from}).",
        )
    if payload.get("verification_status") == "verified":
        validate_traceable_legal_source(
            payload.get("legal_basis"),
            payload.get("official_source"),
            payload.get("official_source_url"),
        )

    new_rule = DeadlineRule(
        rule_code=old_rule.rule_code,
        jurisdiction_code=old_rule.jurisdiction_code,
        name=payload.get("name") or old_rule.name,
        deadline_type=old_rule.deadline_type,
        classification=old_rule.classification,
        trigger_event_type=old_rule.trigger_event_type,
        period_value=payload["period_value"],
        period_unit=payload["period_unit"],
        extension_period_value=payload.get("extension_period_value"),
        extension_period_unit=payload.get("extension_period_unit"),
        calculation_notes=payload.get("calculation_notes"),
        legal_basis=payload["legal_basis"],
        official_source=payload["official_source"],
        official_source_url=payload.get("official_source_url"),
        effective_from=new_effective_from,
        effective_to=None,
        verification_status=payload.get("verification_status", "draft"),
        verified_at=(
            datetime.now(timezone.utc)
            if payload.get("verification_status") == "verified"
            else None
        ),
        verification_notes=payload.get("verification_notes"),
    )
    db.add(new_rule)
    db.flush()

    old_rule.effective_to = new_effective_from - timedelta(days=1)
    old_rule.superseded_by_rule_id = new_rule.id
    db.add(
        AuditLog(
            action="deadline_rule_superseded",
            entity_type="deadline_rule",
            entity_id=str(old_rule.id),
            detail_json=json.dumps(
                {
                    "rule_code": old_rule.rule_code,
                    "old_rule_id": old_rule.id,
                    "new_rule_id": new_rule.id,
                    "new_effective_from": new_effective_from.isoformat(),
                }
            ),
        )
    )
    db.commit()
    db.refresh(old_rule)
    db.refresh(new_rule)
    return old_rule, new_rule


def verify_jurisdiction_rule(
    db: Session,
    rule_id: int,
    legal_basis: str | None = None,
    official_source: str | None = None,
    official_source_url: str | None = None,
    verification_notes: str | None = None,
) -> DeadlineRule:
    rule = db.get(DeadlineRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Deadline rule {rule_id} not found")

    final_basis = legal_basis if legal_basis is not None else rule.legal_basis
    final_source = official_source if official_source is not None else rule.official_source
    final_url = official_source_url if official_source_url is not None else rule.official_source_url
    validate_traceable_legal_source(final_basis, final_source, final_url)

    rule.legal_basis = final_basis.strip()
    rule.official_source = final_source.strip()
    rule.official_source_url = final_url.strip()
    if verification_notes is not None:
        rule.verification_notes = verification_notes.strip() or None
    rule.verification_status = "verified"
    rule.verified_at = datetime.now(timezone.utc)

    db.add(
        AuditLog(
            action="deadline_rule_verified",
            entity_type="deadline_rule",
            entity_id=str(rule.id),
            detail_json=json.dumps(
                {
                    "rule_code": rule.rule_code,
                    "legal_basis": rule.legal_basis,
                    "official_source": rule.official_source,
                    "official_source_url": rule.official_source_url,
                }
            ),
        )
    )
    db.commit()
    db.refresh(rule)
    return rule


CALCULATION_RULE_FIELDS = {
    "period_value",
    "period_unit",
    "extension_period_value",
    "extension_period_unit",
    "trigger_event_type",
    "effective_from",
    "classification",
    "deadline_type",
}


def update_deadline_rule(
    db: Session,
    rule_id: int,
    updates: dict[str, Any],
) -> DeadlineRule:
    """
    Update a jurisdiction deadline rule. Draft/unverified active rules can be edited freely.
    Verified or historical (superseded) rules preserve their historical calculation semantics:
    calculation-affecting fields must go through `supersede_deadline_rule`.
    """
    rule = db.get(DeadlineRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail=f"Deadline rule {rule_id} not found")

    is_locked_rule = rule.verification_status == "verified" or rule.effective_to is not None
    if is_locked_rule:
        for field in CALCULATION_RULE_FIELDS:
            if field in updates and updates[field] != getattr(rule, field):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Verified or historical deadline rules cannot alter period, trigger, or effective dates in place. "
                        "Use Supersede to create a new versioned rule without modifying historical rules."
                    ),
                )

    changed_fields: list[str] = []
    for k, v in updates.items():
        if hasattr(rule, k) and getattr(rule, k) != v:
            setattr(rule, k, v)
            changed_fields.append(k)

    db.add(
        AuditLog(
            action="deadline_rule_updated",
            entity_type="deadline_rule",
            entity_id=str(rule.id),
            detail_json=json.dumps({"rule_code": rule.rule_code, "changed_fields": changed_fields}),
        )
    )
    db.commit()
    db.refresh(rule)
    return rule
