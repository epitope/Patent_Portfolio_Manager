from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.domain import (
    CalendarAuthStartRequest,
    CalendarSelectionRequest,
    CalendarSettingsUpdate,
    CalendarSyncRequest,
)
from app.services.calendar_service import (
    complete_oauth_callback,
    disconnect_calendar,
    get_or_create_connection,
    list_calendar_audit_logs,
    preview_calendar_sync,
    serialize_connection_status,
    start_oauth_flow,
    sync_calendar,
    update_calendar_settings,
    update_deadline_selection,
)

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/status")
def get_calendar_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    return serialize_connection_status(db)


@router.patch("/settings")
def patch_calendar_settings(
    payload: CalendarSettingsUpdate, db: Session = Depends(get_db)
) -> dict[str, Any]:
    conn = update_calendar_settings(db, payload.model_dump(exclude_unset=True))
    return serialize_connection_status(db, conn)


@router.post("/auth/start")
def start_calendar_auth(
    payload: CalendarAuthStartRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return start_oauth_flow(
        db=db,
        redirect_uri=payload.redirect_uri,
        client_id=payload.client_id,
        client_secret=payload.client_secret,
        calendar_id=payload.calendar_id,
        explicit_user_consent=payload.explicit_user_consent,
    )


@router.get("/auth/callback")
def calendar_auth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    format: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    wants_json = format == "json" or "application/json" in (request.headers.get("accept") or "").lower()
    try:
        status_payload = complete_oauth_callback(db=db, code=code, state=state, error=error)
    except HTTPException as exc:
        if wants_json:
            raise
        msg = quote(str(exc.detail))
        return RedirectResponse(url=f"/?tab=calendar&calendar_auth=error&message={msg}", status_code=302)

    if wants_json:
        return JSONResponse(status_code=200, content={"status": "connected", "connection": status_payload})
    return RedirectResponse(url="/?tab=calendar&calendar_auth=success", status_code=302)


@router.post("/disconnect")
def disconnect_calendar_endpoint(db: Session = Depends(get_db)) -> dict[str, Any]:
    return disconnect_calendar(db)


@router.post("/deadlines/selection")
def select_calendar_deadlines(
    payload: CalendarSelectionRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    updated = update_deadline_selection(db, payload.deadline_ids, payload.gcal_sync_enabled)
    return {
        "updated": updated,
        "connection": serialize_connection_status(db, get_or_create_connection(db)),
    }


@router.get("/preview")
def get_calendar_preview(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {
        "connection": serialize_connection_status(db),
        "deadlines": preview_calendar_sync(db),
    }


@router.post("/sync")
def sync_calendar_endpoint(
    payload: CalendarSyncRequest | None = None, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return sync_calendar(db, deadline_ids=payload.deadline_ids if payload else None)


@router.get("/audit-log")
def get_calendar_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    return list_calendar_audit_logs(db, limit=limit)
