from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_config_path, get_disk_usage_info, load_config
from app.core.database import (
    get_db,
    migrate_database_location,
    run_integrity_check,
)
from app.core.network_guard import run_outbound_network_audit
from app.core.vault import check_vault_health, initialize_vault, relocate_vault
from app.models.calendar import CalendarConnection
from app.models.deadlines import Deadline
from app.models.documents_system import AppSetting, BackupHistory, Document
from app.models.financials import CostApproval, Invoice, Payment, Quotation
from app.models.portfolio import PatentApplication, PatentFamily, ProsecutionEvent
from app.schemas.domain import (
    BackupCreateRequest,
    BackupTestRestoreRequest,
    BackupVerifyRequest,
    DatabaseRelocateRequest,
    VaultConfigureRequest,
)
from app.services.backup_service import (
    create_verified_backup,
    get_backup_storage_topology,
    test_restore_backup_archive,
    verify_backup_archive,
)
from app.services.financial_service import generate_expenditure_reports

router = APIRouter(tags=["system"])


def _get_runtime_port_status(request: Request) -> dict[str, Any]:
    """Report active vs preferred loopback port and Calendar OAuth fallback warnings."""
    raw_preferred = os.environ.get("PPM_PREFERRED_PORT", "8765").strip()
    try:
        preferred_port = int(raw_preferred)
    except ValueError:
        preferred_port = 8765

    raw_app_port = os.environ.get("PPM_APP_PORT", "").strip()
    try:
        configured_app_port = int(raw_app_port) if raw_app_port else None
    except ValueError:
        configured_app_port = None

    server_tuple = request.scope.get("server")
    if (
        isinstance(server_tuple, (tuple, list))
        and len(server_tuple) >= 2
        and server_tuple[0] != "testserver"
        and isinstance(server_tuple[1], int)
        and server_tuple[1] > 0
    ):
        active_port = int(server_tuple[1])
    else:
        active_port = configured_app_port if configured_app_port is not None else preferred_port

    explicit_warning = os.environ.get("PPM_PORT_FALLBACK_WARNING", "").strip() or None
    using_fallback_port = bool(explicit_warning) or (active_port != preferred_port)
    port_warning = explicit_warning
    if using_fallback_port and not port_warning:
        port_warning = (
            f"Port {preferred_port} was already in use at launch (another copy of Patent Portfolio Manager may be running). "
            f"Running on fallback port {active_port} instead; Google Calendar sign-in expects "
            f"http://127.0.0.1:{preferred_port}/api/calendar/auth/callback and won't work until port {preferred_port} is free and you relaunch."
        )

    return {
        "active_port": active_port,
        "preferred_port": preferred_port,
        "using_fallback_port": using_fallback_port,
        "port_warning": port_warning,
    }


@router.get("/health")
def health_check(request: Request, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_config()
    vault = check_vault_health(db=db)
    db_disk = get_disk_usage_info(cfg.database_path)
    vault_disk = get_disk_usage_info(cfg.vault_path)
    cal_conn = db.execute(select(CalendarConnection).limit(1)).scalar_one_or_none()
    db_id_row = db.execute(select(AppSetting).where(AppSetting.key == "database_id")).scalar_one_or_none()
    db_id = db_id_row.value if db_id_row else cfg.expected_database_id
    return {
        "status": "ok",
        "base_currency": cfg.base_currency,
        "database_path": cfg.database_path,
        "database_id": db_id,
        "vault": vault,
        "internal_ssd_disk": db_disk,
        "vault_disk": vault_disk,
        "calendar_sync": {
            "is_enabled": bool(cal_conn.is_enabled) if cal_conn else False,
            "connection_status": cal_conn.connection_status if cal_conn else "disconnected",
            "account_label": cal_conn.account_label if cal_conn else None,
        },
        "runtime": _get_runtime_port_status(request),
    }


@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_config()
    today = date.today()
    horizon_90 = today + timedelta(days=90)

    total_families = db.execute(
        select(func.count(PatentFamily.id)).where(PatentFamily.deleted_at.is_(None))
    ).scalar_one()
    apps = (
        db.execute(select(PatentApplication).where(PatentApplication.deleted_at.is_(None)))
        .scalars()
        .all()
    )

    by_jurisdiction: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for a in apps:
        by_jurisdiction[a.jurisdiction_code] = by_jurisdiction.get(a.jurisdiction_code, 0) + 1
        by_status[a.status] = by_status.get(a.status, 0) + 1

    upcoming_deadlines_rows = db.execute(
        select(Deadline, PatentApplication, PatentFamily.internal_ref)
        .join(PatentApplication, Deadline.application_id == PatentApplication.id)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(
            Deadline.status == "upcoming",
            PatentApplication.deleted_at.is_(None),
            PatentFamily.deleted_at.is_(None),
        )
        .order_by(Deadline.due_date.asc())
    ).all()

    upcoming_deadlines: list[dict[str, Any]] = []
    provisional_count = 0
    verified_upcoming_90 = 0
    overdue_count = 0
    for dl, app, fam_ref in upcoming_deadlines_rows:
        if dl.due_date < today:
            overdue_count += 1
        if dl.verification_status == "provisional":
            provisional_count += 1
        if dl.verification_status == "verified" and dl.due_date <= horizon_90:
            verified_upcoming_90 += 1
        if len(upcoming_deadlines) < 12:
            upcoming_deadlines.append(
                {
                    "id": dl.id,
                    "application_id": dl.application_id,
                    "family_internal_ref": fam_ref,
                    "jurisdiction_code": app.jurisdiction_code,
                    "application_number": app.application_number,
                    "title": dl.title,
                    "classification": dl.classification,
                    "due_date": dl.due_date.isoformat(),
                    "verification_status": dl.verification_status,
                    "source_type": dl.source_type,
                    "days_remaining": (dl.due_date - today).days,
                }
            )

    recent_events_rows = db.execute(
        select(ProsecutionEvent, PatentApplication, PatentFamily.internal_ref)
        .join(PatentApplication, ProsecutionEvent.application_id == PatentApplication.id)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(PatentApplication.deleted_at.is_(None))
        .order_by(ProsecutionEvent.event_date.desc(), ProsecutionEvent.id.desc())
        .limit(8)
    ).all()

    doc_count = db.execute(select(func.count(Document.id))).scalar_one()

    fin_rep = generate_expenditure_reports(db)["summary_usd"]

    return {
        "base_currency": cfg.base_currency,
        "kpis": {
            "total_families": total_families,
            "total_applications": len(apps),
            "granted_patents": by_status.get("granted", 0),
            "upcoming_deadlines_90d_verified": verified_upcoming_90,
            "provisional_deadlines_pending_review": provisional_count,
            "overdue_deadlines": overdue_count,
            "indexed_documents": doc_count,
        },
        "applications_by_jurisdiction": [
            {"jurisdiction": k, "count": v} for k, v in sorted(by_jurisdiction.items())
        ],
        "applications_by_status": [
            {"status": k, "count": v} for k, v in sorted(by_status.items())
        ],
        "upcoming_deadlines": upcoming_deadlines,
        "recent_events": [
            {
                "id": ev.id,
                "application_id": ev.application_id,
                "family_internal_ref": fam_ref,
                "jurisdiction_code": app.jurisdiction_code,
                "event_type": ev.event_type,
                "event_date": ev.event_date.isoformat(),
                "summary": ev.summary,
            }
            for ev, app, fam_ref in recent_events_rows
        ],
        "financial_summary_usd": {
            "currency": "USD",
            "quoted_usd": fin_rep["quoted_usd"],
            "approved_usd": fin_rep["approved_usd"],
            "invoiced_usd": fin_rep["invoiced_usd"],
            "paid_usd": fin_rep["paid_settled_usd"],
            "outstanding_usd": fin_rep["outstanding_usd"],
        },
    }


@router.get("/system/storage")
def get_storage_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_config()
    vault = check_vault_health(db=db)
    db_integrity = run_integrity_check()
    doc_count = db.execute(select(func.count(Document.id))).scalar_one()
    return {
        "config_path": str(get_config_path()),
        "base_currency": cfg.base_currency,
        "database_path": cfg.database_path,
        "snapshots_dir": cfg.snapshots_dir,
        "vault_path": cfg.vault_path,
        "backup_dir": cfg.backup_dir,
        "database_disk": get_disk_usage_info(cfg.database_path),
        "vault_disk": get_disk_usage_info(cfg.vault_path),
        "backup_disk": get_disk_usage_info(cfg.backup_dir),
        "backup_storage_topology": get_backup_storage_topology(db),
        "vault_health": vault,
        "database_integrity": db_integrity,
        "document_records_in_db": doc_count,
    }


@router.post("/system/storage/vault/check")
def check_vault_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return check_vault_health(db=db)


@router.post("/system/storage/vault/configure")
def configure_vault_endpoint(
    payload: VaultConfigureRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return relocate_vault(
        payload.new_vault_path,
        payload.mode,
        db,
        confirm_reset_vault=payload.confirm_reset_vault,
    )


@router.post("/system/storage/vault/initialize")
def initialize_vault_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_config()
    return initialize_vault(cfg.vault_path, db, force_new=False)


@router.post("/system/storage/database/relocate")
def relocate_database_endpoint(payload: DatabaseRelocateRequest) -> dict[str, Any]:
    try:
        return migrate_database_location(payload.new_database_path)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/system/storage/db-integrity")
def verify_db_integrity_endpoint() -> dict[str, Any]:
    return run_integrity_check()


@router.get("/system/backups")
def list_backups(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (
        db.execute(select(BackupHistory).order_by(BackupHistory.created_at.desc(), BackupHistory.id.desc()))
        .scalars()
        .all()
    )
    return [
        {
            "id": r.id,
            "archive_path": r.archive_path,
            "archive_sha256": r.archive_sha256,
            "db_sha256": r.db_sha256,
            "vault_included": r.vault_included,
            "file_count": r.file_count,
            "size_bytes": r.size_bytes,
            "verification_status": r.verification_status,
            "secondary_copy_path": r.secondary_copy_path,
            "secondary_verified": r.secondary_verified,
            "notes": r.notes,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/system/backups", status_code=201)
def create_backup_endpoint(payload: BackupCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return create_verified_backup(
        db=db,
        target_dir_str=payload.target_dir,
        include_vault=payload.include_vault,
        secondary_copy_dir_str=payload.secondary_copy_dir,
        notes=payload.notes,
    )


@router.post("/system/backups/verify")
def verify_backup_endpoint(payload: BackupVerifyRequest) -> dict[str, Any]:
    return verify_backup_archive(payload.archive_path)


@router.post("/system/backups/test-restore")
def test_restore_backup_endpoint(
    payload: BackupTestRestoreRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return test_restore_backup_archive(
        db=db,
        archive_path_str=payload.archive_path,
        restore_dir_str=payload.restore_dir,
        keep_restored_files=payload.keep_restored_files,
    )


@router.get("/system/network-audit")
def network_audit_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return run_outbound_network_audit(db)
