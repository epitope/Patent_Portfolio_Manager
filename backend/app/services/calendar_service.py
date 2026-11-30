from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_path
from app.core.network_guard import guarded_http_request, validate_outbound_url
from app.models.calendar import CalendarConnection, CalendarEventMapping
from app.models.deadlines import Deadline
from app.models.documents_system import AuditLog
from app.models.portfolio import PatentApplication, PatentFamily
from app.services.deadline_engine import parse_reminder_days

GOOGLE_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events"
DEFAULT_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DEFAULT_API_BASE_URL = "https://www.googleapis.com/calendar/v3"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _get_google_endpoints() -> dict[str, str]:
    if os.environ.get("PPM_GCAL_TEST_MODE") == "1":
        oauth_base = os.environ.get("PPM_GCAL_OAUTH_BASE_URL", "").strip().rstrip("/")
        api_base = os.environ.get("PPM_GCAL_API_BASE_URL", "").strip().rstrip("/")
        if api_base.endswith("/calendar/v3"):
            api_base = api_base[: -len("/calendar/v3")]
        return {
            "authorize_url": f"{oauth_base}/o/oauth2/v2/auth" if oauth_base else DEFAULT_AUTH_URL,
            "token_url": f"{oauth_base}/token" if oauth_base else DEFAULT_TOKEN_URL,
            "revoke_url": f"{oauth_base}/revoke" if oauth_base else DEFAULT_REVOKE_URL,
            "api_base_url": f"{api_base}/calendar/v3" if api_base else DEFAULT_API_BASE_URL,
        }
    return {
        "authorize_url": DEFAULT_AUTH_URL,
        "token_url": DEFAULT_TOKEN_URL,
        "revoke_url": DEFAULT_REVOKE_URL,
        "api_base_url": DEFAULT_API_BASE_URL,
    }


def get_token_store_path() -> Path:
    return get_config_path().parent / "calendar_tokens.json"


def load_token_store() -> dict[str, Any]:
    path = get_token_store_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_token_store(data: dict[str, Any]) -> Path:
    path = get_token_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    return path


def clear_auth_tokens(keep_pending: bool = False) -> None:
    store = load_token_store()
    new_store: dict[str, Any] = {}
    if keep_pending and "pending_oauth" in store:
        new_store["pending_oauth"] = store["pending_oauth"]
    save_token_store(new_store)


def get_or_create_connection(db: Session) -> CalendarConnection:
    conn = db.execute(select(CalendarConnection).limit(1)).scalar_one_or_none()
    if conn is None:
        conn = CalendarConnection(
            id=1,
            provider="google_calendar",
            is_enabled=False,
            connection_status="disconnected",
            calendar_id="primary",
            allow_provisional_sync=False,
            include_deadline_title=False,
            include_application_number=False,
            include_patent_title=False,
            create_advance_reminder_events=False,
        )
        db.add(conn)
        db.commit()
        db.refresh(conn)
    return conn


def serialize_connection_status(db: Session, conn: CalendarConnection | None = None) -> dict[str, Any]:
    c = conn or get_or_create_connection(db)
    token_path = get_token_store_path()
    store = load_token_store()
    token_mode: str | None = None
    if token_path.exists():
        token_mode = oct(token_path.stat().st_mode & 0o777)

    mappings = (
        db.execute(select(CalendarEventMapping).where(CalendarEventMapping.sync_status == "synced"))
        .scalars()
        .all()
    )
    selected_count = len(
        db.execute(select(Deadline.id).where(Deadline.gcal_sync_enabled.is_(True))).scalars().all()
    )
    return {
        "id": c.id,
        "provider": c.provider,
        "is_enabled": c.is_enabled,
        "connection_status": c.connection_status,
        "account_label": c.account_label,
        "calendar_id": c.calendar_id,
        "calendar_summary": c.calendar_summary,
        "client_id": c.client_id,
        "allow_provisional_sync": c.allow_provisional_sync,
        "include_deadline_title": c.include_deadline_title,
        "include_application_number": c.include_application_number,
        "include_patent_title": c.include_patent_title,
        "create_advance_reminder_events": c.create_advance_reminder_events,
        "connected_at": c.connected_at.isoformat() if c.connected_at else None,
        "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
        "last_sync_status": c.last_sync_status,
        "last_error_message": c.last_error_message,
        "has_stored_token": bool(store.get("access_token") or store.get("refresh_token")),
        "token_storage_path": str(token_path),
        "token_file_mode": token_mode,
        "synced_event_count": len(mappings),
        "selected_deadline_count": selected_count,
    }


def update_calendar_settings(db: Session, updates: dict[str, Any]) -> CalendarConnection:
    conn = get_or_create_connection(db)
    if updates.get("is_enabled") is True and conn.connection_status not in ("connected", "network_error"):
        raise HTTPException(
            status_code=400,
            detail="Connect and explicitly authorize your Google Calendar account before enabling synchronization.",
        )

    changed: list[str] = []
    for key in (
        "is_enabled",
        "calendar_id",
        "calendar_summary",
        "client_id",
        "allow_provisional_sync",
        "include_deadline_title",
        "include_application_number",
        "include_patent_title",
        "create_advance_reminder_events",
    ):
        if key in updates and updates[key] is not None:
            new_val = updates[key].strip() if isinstance(updates[key], str) else updates[key]
            if getattr(conn, key) != new_val:
                setattr(conn, key, new_val)
                changed.append(key)

    if changed:
        db.add(
            AuditLog(
                action="calendar_settings_updated",
                entity_type="calendar",
                entity_id="google_calendar",
                detail_json=json.dumps(
                    {
                        "changed_fields": changed,
                        "is_enabled": conn.is_enabled,
                        "allow_provisional_sync": conn.allow_provisional_sync,
                        "include_deadline_title": conn.include_deadline_title,
                        "include_application_number": conn.include_application_number,
                        "include_patent_title": conn.include_patent_title,
                    }
                ),
            )
        )
    db.commit()
    db.refresh(conn)
    return conn


def start_oauth_flow(
    db: Session,
    *,
    redirect_uri: str,
    client_id: str,
    client_secret: str | None = None,
    calendar_id: str = "primary",
    explicit_user_consent: bool = False,
) -> dict[str, Any]:
    if not explicit_user_consent:
        raise HTTPException(
            status_code=400,
            detail="Explicit user consent confirmation is required before initiating Google Calendar authorization.",
        )
    clean_client_id = client_id.strip()
    if len(clean_client_id) < 4:
        raise HTTPException(status_code=400, detail="Valid Google OAuth Client ID is required.")

    endpoints = _get_google_endpoints()
    authorize_url = validate_outbound_url(endpoints["authorize_url"], purpose="google_oauth_authorize")

    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    challenge_bytes = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(challenge_bytes).decode("ascii").rstrip("=")

    store = load_token_store()
    if client_secret is not None and client_secret.strip():
        store["client_secret"] = client_secret.strip()
    elif "client_secret" not in store:
        store.pop("client_secret", None)
    store["pending_oauth"] = {
        "state": state,
        "code_verifier": code_verifier,
        "redirect_uri": redirect_uri.strip(),
        "client_id": clean_client_id,
        "calendar_id": calendar_id.strip() or "primary",
        "created_at": _utcnow().isoformat(),
    }
    save_token_store(store)

    conn = get_or_create_connection(db)
    conn.client_id = clean_client_id
    conn.calendar_id = calendar_id.strip() or "primary"
    conn.connection_status = "pending_auth"
    conn.last_error_message = None

    db.add(
        AuditLog(
            action="calendar_auth_started",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps(
                {
                    "calendar_id": conn.calendar_id,
                    "scope": GOOGLE_CALENDAR_SCOPE,
                    "redirect_uri": redirect_uri.strip(),
                }
            ),
        )
    )
    db.commit()
    db.refresh(conn)

    params = urlencode(
        {
            "client_id": clean_client_id,
            "redirect_uri": redirect_uri.strip(),
            "response_type": "code",
            "scope": GOOGLE_CALENDAR_SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
        }
    )
    return {
        "authorization_url": f"{authorize_url}?{params}",
        "state": state,
        "scope": GOOGLE_CALENDAR_SCOPE,
        "connection": serialize_connection_status(db, conn),
    }


def complete_oauth_callback(
    db: Session,
    *,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    conn = get_or_create_connection(db)
    store = load_token_store()
    pending = store.get("pending_oauth")

    if error:
        conn.connection_status = "disconnected"
        conn.is_enabled = False
        conn.last_error_message = f"Google OAuth authorization error: {error}"
        store.pop("pending_oauth", None)
        save_token_store(store)
        db.add(
            AuditLog(
                action="calendar_auth_failed",
                entity_type="calendar",
                entity_id="google_calendar",
                detail_json=json.dumps({"error": error}),
            )
        )
        db.commit()
        raise HTTPException(status_code=400, detail=f"Google OAuth authorization failed: {error}")

    if not pending or not state or not code:
        raise HTTPException(status_code=400, detail="Missing or expired OAuth state/authorization code.")

    if not secrets.compare_digest(str(pending.get("state", "")), str(state)):
        raise HTTPException(status_code=400, detail="OAuth CSRF state mismatch.")

    endpoints = _get_google_endpoints()
    form_data = {
        "code": code,
        "client_id": pending["client_id"],
        "code_verifier": pending["code_verifier"],
        "redirect_uri": pending["redirect_uri"],
        "grant_type": "authorization_code",
    }
    if store.get("client_secret"):
        form_data["client_secret"] = store["client_secret"]

    try:
        resp = guarded_http_request(
            "POST",
            endpoints["token_url"],
            purpose="google_oauth_token_exchange",
            data=form_data,
        )
    except httpx.RequestError as exc:
        conn.connection_status = "network_error"
        conn.is_enabled = False
        conn.last_error_message = f"Network error during OAuth token exchange: {exc}"
        db.add(
            AuditLog(
                action="calendar_auth_failed",
                entity_type="calendar",
                entity_id="google_calendar",
                detail_json=json.dumps({"error": str(exc)}),
            )
        )
        db.commit()
        raise HTTPException(status_code=503, detail=conn.last_error_message) from exc

    if resp.status_code >= 400:
        conn.connection_status = "disconnected"
        conn.is_enabled = False
        conn.last_error_message = f"OAuth token exchange rejected ({resp.status_code}): {resp.text[:300]}"
        store.pop("pending_oauth", None)
        save_token_store(store)
        db.add(
            AuditLog(
                action="calendar_auth_failed",
                entity_type="calendar",
                entity_id="google_calendar",
                detail_json=json.dumps({"status_code": resp.status_code}),
            )
        )
        db.commit()
        raise HTTPException(status_code=400, detail=conn.last_error_message)

    tok_payload = resp.json()
    expires_in = int(tok_payload.get("expires_in", 3600))
    expires_at = _utcnow() + timedelta(seconds=max(60, expires_in))

    store.pop("pending_oauth", None)
    store["access_token"] = tok_payload["access_token"]
    if tok_payload.get("refresh_token"):
        store["refresh_token"] = tok_payload["refresh_token"]
    store["token_type"] = tok_payload.get("token_type", "Bearer")
    store["scope"] = tok_payload.get("scope", GOOGLE_CALENDAR_SCOPE)
    store["expires_at"] = expires_at.isoformat()
    save_token_store(store)

    account_label = (
        tok_payload.get("account_label")
        or tok_payload.get("email")
        or f"Google OAuth ({conn.client_id[:14]}...)"
    )
    conn.connection_status = "connected"
    conn.is_enabled = True
    conn.account_label = str(account_label)[:160]
    conn.connected_at = _utcnow()
    conn.last_error_message = None

    db.add(
        AuditLog(
            action="calendar_connected",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps(
                {
                    "account_label": conn.account_label,
                    "calendar_id": conn.calendar_id,
                    "scope": store["scope"],
                }
            ),
        )
    )
    db.commit()
    db.refresh(conn)
    return serialize_connection_status(db, conn)


def disconnect_calendar(db: Session) -> dict[str, Any]:
    """
    Revoke OAuth token (best-effort), wipe local token file, disable sync,
    and preserve ALL local deadlines and historical records safely.
    """
    conn = get_or_create_connection(db)
    store = load_token_store()
    endpoints = _get_google_endpoints()
    revoked_remote = False

    token_to_revoke = store.get("refresh_token") or store.get("access_token")
    if token_to_revoke:
        try:
            resp = guarded_http_request(
                "POST",
                endpoints["revoke_url"],
                purpose="google_oauth_revoke",
                data={"token": token_to_revoke},
            )
            revoked_remote = resp.status_code < 400
        except Exception:
            revoked_remote = False

    clear_auth_tokens(keep_pending=False)
    conn.is_enabled = False
    conn.connection_status = "disconnected"
    conn.account_label = None
    conn.last_error_message = None
    conn.last_sync_status = "disconnected"

    db.add(
        AuditLog(
            action="calendar_disconnected",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps(
                {
                    "revoked_remote": revoked_remote,
                    "local_deadlines_preserved": True,
                }
            ),
        )
    )
    db.commit()
    db.refresh(conn)
    return {
        "revoked_remote": revoked_remote,
        "connection": serialize_connection_status(db, conn),
    }


def _category_prefix(classification: str) -> str:
    if classification == "statutory_non_extendable":
        return "[STATUTORY - NON-EXTENDABLE]"
    if classification == "statutory_extendable":
        return "[STATUTORY DEADLINE]"
    if classification == "annuity":
        return "[STATUTORY ANNUITY]"
    return "[INTERNAL REMINDER]"


def _verification_prefix(dl: Deadline) -> str:
    if dl.verification_status == "verified":
        return "[VERIFIED]"
    if dl.source_type == "ai_extracted":
        return "[PROVISIONAL - AI DRAFT - UNVERIFIED]"
    return "[PROVISIONAL - UNVERIFIED]"


class _PrivacyLeakDetectedError(Exception):
    def __init__(self, policy_code: str, message: str) -> None:
        super().__init__(message)
        self.policy_code = policy_code
        self.message = message


ALLOWED_PRIVATE_PROP_KEYS: frozenset[str] = frozenset(
    {
        "ppm_source",
        "ppm_deadline_id",
        "ppm_event_role",
        "ppm_category",
        "ppm_verification_status",
    }
)


def _render_segments(segments: list[tuple[str, str]]) -> tuple[str, str]:
    rendered = "".join(text for _kind, text in segments)
    variable_only = "\n".join(text for kind, text in segments if kind == "variable" and text)
    return rendered, variable_only


def _check_variable_payload_leaks(
    *,
    variable_text: str,
    private_props: dict[str, Any],
    dl: Deadline,
    app: PatentApplication,
    family_ref: str,
    family_title: str | None,
    conn: CalendarConnection,
) -> None:
    unexpected_keys = set(private_props.keys()) - ALLOWED_PRIVATE_PROP_KEYS
    if unexpected_keys:
        raise _PrivacyLeakDetectedError(
            "unexpected_extended_properties",
            f"Blocked unexpected extendedProperties keys: {sorted(unexpected_keys)}",
        )

    variable_lower = variable_text.lower()
    allowed_identity = {family_ref.strip().lower(), app.jurisdiction_code.strip().lower()}

    if not conn.include_application_number and app.application_number:
        tok = app.application_number.strip().lower()
        if len(tok) >= 4 and tok not in allowed_identity and tok in variable_lower:
            raise _PrivacyLeakDetectedError(
                "application_number_disclosed",
                "Blocked by privacy guard: unauthorized application number detected in variable event text.",
            )
    if not conn.include_deadline_title and dl.title:
        tok = dl.title.strip().lower()
        if len(tok) >= 5 and tok not in allowed_identity and tok in variable_lower:
            raise _PrivacyLeakDetectedError(
                "deadline_title_disclosed",
                "Blocked by privacy guard: unauthorized deadline title detected in variable event text.",
            )
    if not conn.include_patent_title:
        for candidate in (app.title, family_title):
            tok = (candidate or "").strip().lower()
            if len(tok) >= 5 and tok not in allowed_identity and tok in variable_lower:
                raise _PrivacyLeakDetectedError(
                    "patent_title_disclosed",
                    "Blocked by privacy guard: unauthorized patent title detected in variable event text.",
                )
    if dl.notes and dl.notes.strip():
        tok = dl.notes.strip().lower()
        if len(tok) >= 6 and tok not in allowed_identity and tok in variable_lower:
            raise _PrivacyLeakDetectedError(
                "deadline_notes_disclosed",
                "Blocked by privacy guard: confidential deadline notes detected in variable event text.",
            )


def build_event_payloads_with_reason(
    dl: Deadline,
    app: PatentApplication,
    family_ref: str,
    family_title: str | None,
    conn: CalendarConnection,
) -> tuple[str, list[dict[str, Any]], str | None]:
    """
    Construct data-minimized Google Calendar Event payloads for a deadline.
    Returns (eligibility_state, events_list, block_reason) where eligibility_state is one of:
    'eligible', 'blocked_provisional', 'blocked_privacy_check', 'inactive', 'not_selected'.
    """
    if not dl.gcal_sync_enabled:
        return "not_selected", [], None
    if dl.status != "upcoming" or dl.verification_status == "rejected":
        return "inactive", [], None
    if dl.verification_status == "provisional" and not conn.allow_provisional_sync:
        return "blocked_provisional", [], None

    ver_tag = _verification_prefix(dl)
    cat_tag = _category_prefix(dl.classification)
    category_kind = "internal_reminder" if dl.classification == "internal_reminder" else "statutory"
    reminder_days = parse_reminder_days(dl.reminder_days_json)

    summary_segments: list[tuple[str, str]] = [
        ("static", f"{ver_tag} {cat_tag} "),
        ("variable", family_ref),
        ("static", " ("),
        ("variable", app.jurisdiction_code),
        ("static", f") - DL#{dl.id}"),
    ]
    if conn.include_deadline_title and dl.title:
        summary_segments.extend([("static", ": "), ("variable", dl.title.strip())])
    if conn.include_application_number and app.application_number:
        summary_segments.extend([("static", " ["), ("variable", app.application_number.strip()), ("static", "]")])
    if conn.include_patent_title and (app.title or family_title):
        summary_segments.extend(
            [("static", " | "), ("variable", (app.title or family_title or "").strip()[:80])]
        )
    primary_summary_raw, primary_var_summary = _render_segments(summary_segments)
    primary_summary = primary_summary_raw[:280]

    ver_desc = (
        "Verified"
        if dl.verification_status == "verified"
        else "PROVISIONAL - NOT LEGALLY VERIFIED (review and verify manually before relying)"
    )
    cat_desc = (
        "Internal Reminder (Non-Statutory)"
        if category_kind == "internal_reminder"
        else f"Statutory ({dl.classification})"
    )
    desc_segments: list[tuple[str, str]] = [
        ("static", "Source: Patent Portfolio Manager (Local)\n"),
        ("static", f"Deadline Ref: DL#{dl.id}\nMatter: "),
        ("variable", family_ref),
        ("static", " | Jurisdiction: "),
        ("variable", app.jurisdiction_code),
        ("static", f"\nCategory: {cat_desc}\nVerification Status: {ver_desc}"),
    ]
    if reminder_days:
        desc_segments.append(
            ("static", "\nConfigured Reminder Schedule: " + ", ".join(f"{d}d before" for d in reminder_days))
        )
    if conn.include_application_number and app.application_number:
        desc_segments.extend([("static", "\nApplication No.: "), ("variable", app.application_number.strip())])
    if conn.include_deadline_title and dl.title:
        desc_segments.extend([("static", "\nItem: "), ("variable", dl.title.strip())])
    if conn.include_patent_title and (app.title or family_title):
        desc_segments.extend(
            [("static", "\nTitle: "), ("variable", (app.title or family_title or "").strip()[:140])]
        )
    desc_segments.append(
        ("static", "\nConfidential documents, attorneys, notes, and financial records remain strictly local.")
    )
    primary_description, primary_var_desc = _render_segments(desc_segments)

    # Google Calendar v3 limits reminder overrides to 0..40320 minutes (<= 28 days) and <= 5 overrides
    popup_overrides = [
        {"method": "popup", "minutes": min(d * 1440, 40320)}
        for d in reminder_days
        if 1 <= d <= 28
    ][:5]
    if not popup_overrides:
        popup_overrides = [{"method": "popup", "minutes": 1440}]

    primary_private = {
        "ppm_source": "ppm_local",
        "ppm_deadline_id": str(dl.id),
        "ppm_event_role": "primary",
        "ppm_category": category_kind,
        "ppm_verification_status": dl.verification_status,
    }
    primary_body: dict[str, Any] = {
        "summary": primary_summary,
        "description": primary_description,
        "start": {"date": dl.due_date.isoformat()},
        "end": {"date": (dl.due_date + timedelta(days=1)).isoformat()},
        "transparency": "transparent" if category_kind == "internal_reminder" else "opaque",
        "reminders": {
            "useDefault": False,
            "overrides": popup_overrides,
        },
        "extendedProperties": {"private": primary_private},
    }

    try:
        _check_variable_payload_leaks(
            variable_text=f"{primary_var_summary}\n{primary_var_desc}",
            private_props=primary_private,
            dl=dl,
            app=app,
            family_ref=family_ref,
            family_title=family_title,
            conn=conn,
        )
    except _PrivacyLeakDetectedError as exc:
        return "blocked_privacy_check", [], exc.message

    primary_hash = hashlib.sha256(json.dumps(primary_body, sort_keys=True).encode("utf-8")).hexdigest()[:32]

    events: list[dict[str, Any]] = [
        {
            "event_role": "primary",
            "due_date": dl.due_date,
            "payload": primary_body,
            "payload_hash": primary_hash,
        }
    ]

    if conn.create_advance_reminder_events:
        for d in [day for day in reminder_days if day > 28][:5]:
            alert_date = dl.due_date - timedelta(days=d)
            role = f"reminder_{d}d"
            alert_sum_segments: list[tuple[str, str]] = [
                ("static", f"{ver_tag} [ADVANCE ALERT -{d}d] {cat_tag} "),
                ("variable", family_ref),
                ("static", " ("),
                ("variable", app.jurisdiction_code),
                ("static", f") - DL#{dl.id}"),
            ]
            if conn.include_deadline_title and dl.title:
                alert_sum_segments.extend([("static", ": "), ("variable", dl.title.strip())])
            alert_sum_raw, alert_var_sum = _render_segments(alert_sum_segments)
            alert_summary = alert_sum_raw[:280]

            alert_desc_segments: list[tuple[str, str]] = [
                ("static", "Source: Patent Portfolio Manager (Local)\n"),
                ("static", f"Advance Reminder: {d} days before DL#{dl.id} (Due {dl.due_date.isoformat()})\nMatter: "),
                ("variable", family_ref),
                ("static", " | Jurisdiction: "),
                ("variable", app.jurisdiction_code),
                ("static", f"\nCategory: {cat_desc}\nVerification Status: {ver_desc}\n"),
                ("static", "Confidential documents, attorneys, notes, and financial records remain strictly local."),
            ]
            alert_desc, alert_var_desc = _render_segments(alert_desc_segments)

            alert_private = {
                "ppm_source": "ppm_local",
                "ppm_deadline_id": str(dl.id),
                "ppm_event_role": role,
                "ppm_category": category_kind,
                "ppm_verification_status": dl.verification_status,
            }
            alert_body: dict[str, Any] = {
                "summary": alert_summary,
                "description": alert_desc,
                "start": {"date": alert_date.isoformat()},
                "end": {"date": (alert_date + timedelta(days=1)).isoformat()},
                "transparency": "transparent",
                "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]},
                "extendedProperties": {"private": alert_private},
            }
            try:
                _check_variable_payload_leaks(
                    variable_text=f"{alert_var_sum}\n{alert_var_desc}",
                    private_props=alert_private,
                    dl=dl,
                    app=app,
                    family_ref=family_ref,
                    family_title=family_title,
                    conn=conn,
                )
            except _PrivacyLeakDetectedError as exc:
                return "blocked_privacy_check", [], exc.message

            alert_hash = hashlib.sha256(json.dumps(alert_body, sort_keys=True).encode("utf-8")).hexdigest()[:32]
            events.append(
                {
                    "event_role": role,
                    "due_date": alert_date,
                    "payload": alert_body,
                    "payload_hash": alert_hash,
                }
            )

    return "eligible", events, None


def build_event_payloads_for_deadline(
    dl: Deadline,
    app: PatentApplication,
    family_ref: str,
    family_title: str | None,
    conn: CalendarConnection,
) -> tuple[str, list[dict[str, Any]]]:
    eligibility, events, _reason = build_event_payloads_with_reason(
        dl, app, family_ref, family_title, conn
    )
    return eligibility, events


def update_deadline_selection(db: Session, deadline_ids: list[int], gcal_sync_enabled: bool) -> list[dict[str, Any]]:
    deadlines = (
        db.execute(select(Deadline).where(Deadline.id.in_(deadline_ids)))
        .scalars()
        .all()
    )
    if len(deadlines) != len(set(deadline_ids)):
        raise HTTPException(status_code=404, detail="One or more specified deadlines were not found.")

    for dl in deadlines:
        dl.gcal_sync_enabled = gcal_sync_enabled

    db.add(
        AuditLog(
            action="calendar_selection_updated",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps(
                {
                    "deadline_ids": sorted(set(deadline_ids)),
                    "gcal_sync_enabled": gcal_sync_enabled,
                }
            ),
        )
    )
    db.commit()
    return [
        {"id": dl.id, "gcal_sync_enabled": dl.gcal_sync_enabled, "verification_status": dl.verification_status}
        for dl in deadlines
    ]


def preview_calendar_sync(db: Session) -> list[dict[str, Any]]:
    conn = get_or_create_connection(db)
    rows = db.execute(
        select(Deadline, PatentApplication, PatentFamily)
        .join(PatentApplication, Deadline.application_id == PatentApplication.id)
        .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
        .where(PatentApplication.deleted_at.is_(None), PatentFamily.deleted_at.is_(None))
        .order_by(Deadline.due_date.asc(), Deadline.id.asc())
    ).all()

    mappings = (
        db.execute(select(CalendarEventMapping).where(CalendarEventMapping.sync_status != "deleted"))
        .scalars()
        .all()
    )
    map_by_dl: dict[int, list[CalendarEventMapping]] = {}
    for mp in mappings:
        if mp.deadline_id is not None:
            map_by_dl.setdefault(mp.deadline_id, []).append(mp)

    items: list[dict[str, Any]] = []
    for dl, app, fam in rows:
        eligibility, payloads, privacy_reason = build_event_payloads_with_reason(
            dl, app, fam.internal_ref, fam.title, conn
        )
        dl_maps = {m.event_role: m for m in map_by_dl.get(dl.id, [])}
        primary_map = dl_maps.get("primary")

        if any(m.sync_status == "error" for m in dl_maps.values()):
            sync_state = "error"
        elif eligibility == "eligible":
            primary_payload = payloads[0]
            if primary_map and primary_map.sync_status == "synced" and primary_map.payload_hash == primary_payload["payload_hash"]:
                sync_state = "synced"
            elif primary_map and primary_map.sync_status == "synced":
                sync_state = "pending_update"
            else:
                sync_state = "pending_create"
        elif dl_maps:
            sync_state = f"pending_delete ({eligibility})"
        else:
            sync_state = eligibility

        items.append(
            {
                "deadline_id": dl.id,
                "application_id": dl.application_id,
                "family_internal_ref": fam.internal_ref,
                "jurisdiction_code": app.jurisdiction_code,
                "application_number": app.application_number,
                "local_title": dl.title,
                "due_date": dl.due_date.isoformat(),
                "status": dl.status,
                "classification": dl.classification,
                "is_statutory": dl.classification != "internal_reminder",
                "verification_status": dl.verification_status,
                "source_type": dl.source_type,
                "gcal_sync_enabled": dl.gcal_sync_enabled,
                "eligibility": eligibility,
                "privacy_block_reason": privacy_reason,
                "sync_state": sync_state,
                "gcal_event_id": dl.gcal_event_id or (primary_map.gcal_event_id if primary_map else None),
                "gcal_last_synced_at": dl.gcal_last_synced_at.isoformat() if dl.gcal_last_synced_at else None,
                "outbound_events": [
                    {
                        "event_role": ev["event_role"],
                        "due_date": ev["due_date"].isoformat(),
                        "payload": ev["payload"],
                        "payload_hash": ev["payload_hash"],
                    }
                    for ev in payloads
                ],
            }
        )
    return items


class _RevokedAuthError(Exception):
    pass


class _NetworkOrServerError(Exception):
    pass


def _ensure_valid_access_token(db: Session, conn: CalendarConnection) -> str:
    store = load_token_store()
    access_token = store.get("access_token")
    refresh_token = store.get("refresh_token")
    expires_raw = store.get("expires_at")
    endpoints = _get_google_endpoints()

    needs_refresh = not bool(access_token)
    if access_token and expires_raw:
        try:
            exp_dt = datetime.fromisoformat(expires_raw)
            if exp_dt <= (_utcnow() + timedelta(seconds=60)):
                needs_refresh = True
        except Exception:
            needs_refresh = True

    if not needs_refresh and access_token:
        return str(access_token)

    if not refresh_token:
        raise _RevokedAuthError("Google Calendar access token missing or expired and no refresh token is available.")

    form = {
        "client_id": conn.client_id or "",
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    if store.get("client_secret"):
        form["client_secret"] = store["client_secret"]

    try:
        resp = guarded_http_request("POST", endpoints["token_url"], purpose="google_oauth_refresh", data=form)
    except httpx.RequestError as exc:
        raise _NetworkOrServerError(f"Network error refreshing Google Calendar token: {exc}") from exc

    if resp.status_code in (400, 401, 403):
        raise _RevokedAuthError(f"Google OAuth refresh rejected ({resp.status_code}): {resp.text[:250]}")
    if resp.status_code >= 500:
        raise _NetworkOrServerError(f"Google OAuth server error ({resp.status_code}).")

    tok = resp.json()
    new_access = tok["access_token"]
    expires_in = int(tok.get("expires_in", 3600))
    store["access_token"] = new_access
    if tok.get("refresh_token"):
        store["refresh_token"] = tok["refresh_token"]
    store["expires_at"] = (_utcnow() + timedelta(seconds=max(60, expires_in))).isoformat()
    save_token_store(store)
    return str(new_access)


def _find_existing_remote_event(
    api_base: str,
    calendar_id: str,
    token: str,
    deadline_id: int,
    event_role: str,
) -> str | None:
    cal_enc = quote(calendar_id, safe="")
    url = f"{api_base}/calendars/{cal_enc}/events"
    params = [
        ("privateExtendedProperty", f"ppm_deadline_id={deadline_id}"),
        ("privateExtendedProperty", f"ppm_event_role={event_role}"),
        ("showDeleted", "false"),
    ]
    resp = guarded_http_request(
        "GET",
        url,
        purpose="google_calendar_lookup_event",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 401:
        raise _RevokedAuthError("Google Calendar access revoked (401 during event lookup).")
    if resp.status_code >= 500:
        raise _NetworkOrServerError(f"Google Calendar lookup failed ({resp.status_code}).")
    if resp.status_code >= 400:
        raise _NetworkOrServerError(f"Google Calendar lookup error ({resp.status_code}): {resp.text[:200]}")

    items = resp.json().get("items") or []
    active_items = [it for it in items if it.get("status") != "cancelled" and it.get("id")]
    if active_items:
        return str(active_items[0]["id"])
    return None


def _delete_remote_event(
    api_base: str,
    calendar_id: str,
    token: str,
    event_id: str,
) -> None:
    cal_enc = quote(calendar_id, safe="")
    ev_enc = quote(event_id, safe="")
    url = f"{api_base}/calendars/{cal_enc}/events/{ev_enc}"
    resp = guarded_http_request(
        "DELETE",
        url,
        purpose="google_calendar_delete_event",
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code in (200, 204, 404, 410):
        return
    if resp.status_code == 401:
        raise _RevokedAuthError("Google Calendar access revoked (401 during event delete).")
    if resp.status_code >= 500:
        raise _NetworkOrServerError(f"Google Calendar delete failed ({resp.status_code}).")
    raise _NetworkOrServerError(f"Google Calendar delete error ({resp.status_code}): {resp.text[:200]}")


def _handle_sync_failure(
    db: Session,
    conn: CalendarConnection,
    *,
    is_revoked: bool,
    message: str,
) -> None:
    if is_revoked:
        clear_auth_tokens(keep_pending=False)
        conn.connection_status = "revoked_or_expired"
        conn.last_sync_status = "auth_revoked"
        conn.last_error_message = message
        db.add(
            AuditLog(
                action="calendar_auth_revoked",
                entity_type="calendar",
                entity_id="google_calendar",
                detail_json=json.dumps({"error": message, "local_deadlines_preserved": True}),
            )
        )
        db.commit()
        raise HTTPException(
            status_code=401,
            detail=f"{message} Local deadlines were preserved safely. Re-authorize your Google account to resume sync.",
        )

    conn.connection_status = "network_error"
    conn.last_sync_status = "network_error"
    conn.last_error_message = message
    db.add(
        AuditLog(
            action="calendar_sync_network_error",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps({"error": message, "local_deadlines_preserved": True}),
        )
    )
    db.commit()
    raise HTTPException(
        status_code=503,
        detail=f"{message} All local deadlines remain intact.",
    )


def sync_calendar(db: Session, deadline_ids: list[int] | None = None) -> dict[str, Any]:
    conn = get_or_create_connection(db)
    if not conn.is_enabled:
        raise HTTPException(
            status_code=400,
            detail="Google Calendar synchronization is disabled. Enable sync after explicit authorization.",
        )
    if conn.connection_status in ("disconnected", "pending_auth", "revoked_or_expired"):
        raise HTTPException(
            status_code=401,
            detail=f"Google Calendar is not authorized (status: {conn.connection_status}). Connect your account first.",
        )

    endpoints = _get_google_endpoints()
    api_base = validate_outbound_url(endpoints["api_base_url"] + "/", purpose="google_calendar_api_base").rstrip("/")

    try:
        token = _ensure_valid_access_token(db, conn)
    except _RevokedAuthError as exc:
        _handle_sync_failure(db, conn, is_revoked=True, message=str(exc))
    except _NetworkOrServerError as exc:
        _handle_sync_failure(db, conn, is_revoked=False, message=str(exc))

    created_count = 0
    updated_count = 0
    deleted_count = 0
    unchanged_count = 0
    skipped_provisional_count = 0
    skipped_privacy_count = 0

    try:
        rows = db.execute(
            select(Deadline, PatentApplication, PatentFamily)
            .join(PatentApplication, Deadline.application_id == PatentApplication.id)
            .join(PatentFamily, PatentApplication.family_id == PatentFamily.id)
            .where(PatentApplication.deleted_at.is_(None), PatentFamily.deleted_at.is_(None))
            .order_by(Deadline.id.asc())
        ).all()

        target_set = set(deadline_ids) if deadline_ids is not None else None
        desired_by_dl: dict[int, tuple[Deadline, list[dict[str, Any]]]] = {}
        eligible_states: dict[int, str] = {}

        for dl, app, fam in rows:
            if target_set is not None and dl.id not in target_set:
                continue
            eligibility, events, privacy_reason = build_event_payloads_with_reason(
                dl, app, fam.internal_ref, fam.title, conn
            )
            eligible_states[dl.id] = eligibility
            if eligibility == "blocked_provisional":
                skipped_provisional_count += 1
            elif eligibility == "blocked_privacy_check":
                skipped_privacy_count += 1
                db.add(
                    AuditLog(
                        action="calendar_event_blocked_privacy_check",
                        entity_type="calendar",
                        entity_id=f"deadline:{dl.id}",
                        detail_json=json.dumps(
                            {
                                "deadline_id": dl.id,
                                "reason": privacy_reason,
                            }
                        ),
                    )
                )
            desired_by_dl[dl.id] = (dl, events)

        active_mappings = (
            db.execute(
                select(CalendarEventMapping).where(CalendarEventMapping.sync_status != "deleted")
            )
            .scalars()
            .all()
        )
        mappings_by_key: dict[tuple[int, str], CalendarEventMapping] = {}

        # 1. Cleanup orphaned/pending_delete or obsolete role mappings
        for mp in active_mappings:
            should_delete = False
            if mp.sync_status == "pending_delete" or mp.deadline_id is None:
                should_delete = True
            elif target_set is None or mp.deadline_id in target_set:
                dl_entry = desired_by_dl.get(mp.deadline_id)
                if dl_entry is None:
                    should_delete = True
                else:
                    desired_roles = {ev["event_role"] for ev in dl_entry[1]}
                    if mp.event_role not in desired_roles or mp.calendar_id != conn.calendar_id:
                        should_delete = True

            if should_delete:
                _delete_remote_event(api_base, mp.calendar_id, token, mp.gcal_event_id)
                mp.sync_status = "deleted"
                mp.last_synced_at = _utcnow()
                deleted_count += 1
                if mp.deadline_id is not None and mp.event_role == "primary":
                    dl_obj = db.get(Deadline, mp.deadline_id)
                    if dl_obj is not None:
                        dl_obj.gcal_event_id = None
                        dl_obj.gcal_sync_hash = None
                db.add(
                    AuditLog(
                        action="calendar_event_deleted",
                        entity_type="calendar",
                        entity_id=mp.gcal_event_id,
                        detail_json=json.dumps(
                            {
                                "deadline_id": mp.deadline_id,
                                "event_role": mp.event_role,
                                "reason": "Deadline cancelled, completed, deleted, deselected, or provisional-blocked",
                            }
                        ),
                    )
                )
            elif mp.deadline_id is not None:
                mappings_by_key[(mp.deadline_id, mp.event_role)] = mp

        # 2. Upsert desired events (idempotent)
        cal_enc = quote(conn.calendar_id, safe="")
        for dl_id, (dl, events) in desired_by_dl.items():
            for ev in events:
                role = ev["event_role"]
                payload = ev["payload"]
                p_hash = ev["payload_hash"]
                mp = mappings_by_key.get((dl_id, role))

                if mp and mp.sync_status == "synced" and mp.payload_hash == p_hash and mp.calendar_id == conn.calendar_id:
                    unchanged_count += 1
                    continue

                remote_id = mp.gcal_event_id if (mp and mp.calendar_id == conn.calendar_id) else None
                if not remote_id:
                    remote_id = _find_existing_remote_event(api_base, conn.calendar_id, token, dl_id, role)

                if remote_id:
                    ev_enc = quote(remote_id, safe="")
                    put_url = f"{api_base}/calendars/{cal_enc}/events/{ev_enc}"
                    resp = guarded_http_request(
                        "PUT",
                        put_url,
                        purpose="google_calendar_update_event",
                        json=payload,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    if resp.status_code == 401:
                        raise _RevokedAuthError("Google Calendar access revoked (401 during event update).")
                    if resp.status_code in (404, 410):
                        remote_id = None
                    elif resp.status_code >= 500:
                        raise _NetworkOrServerError(f"Google Calendar update failed ({resp.status_code}).")
                    elif resp.status_code >= 400:
                        raise _NetworkOrServerError(f"Google Calendar update error ({resp.status_code}): {resp.text[:200]}")
                    else:
                        data = resp.json()
                        remote_id = str(data.get("id") or remote_id)
                        updated_count += 1
                        action_name = "calendar_event_updated"

                if not remote_id:
                    post_url = f"{api_base}/calendars/{cal_enc}/events"
                    resp = guarded_http_request(
                        "POST",
                        post_url,
                        purpose="google_calendar_create_event",
                        json=payload,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    if resp.status_code == 401:
                        raise _RevokedAuthError("Google Calendar access revoked (401 during event create).")
                    if resp.status_code >= 500:
                        raise _NetworkOrServerError(f"Google Calendar create failed ({resp.status_code}).")
                    if resp.status_code >= 400:
                        raise _NetworkOrServerError(f"Google Calendar create error ({resp.status_code}): {resp.text[:200]}")
                    data = resp.json()
                    remote_id = str(data["id"])
                    created_count += 1
                    action_name = "calendar_event_created"

                now_ts = _utcnow()
                if mp is None:
                    mp = CalendarEventMapping(
                        deadline_id=dl_id,
                        calendar_id=conn.calendar_id,
                        event_role=role,
                        gcal_event_id=remote_id,
                        payload_hash=p_hash,
                        last_transmitted_summary=payload["summary"],
                        last_due_date=ev["due_date"],
                        sync_status="synced",
                        last_synced_at=now_ts,
                    )
                    db.add(mp)
                else:
                    mp.calendar_id = conn.calendar_id
                    mp.gcal_event_id = remote_id
                    mp.payload_hash = p_hash
                    mp.last_transmitted_summary = payload["summary"]
                    mp.last_due_date = ev["due_date"]
                    mp.sync_status = "synced"
                    mp.last_synced_at = now_ts
                    mp.last_error = None

                if role == "primary":
                    dl.gcal_event_id = remote_id
                    dl.gcal_last_synced_at = now_ts
                    dl.gcal_sync_hash = p_hash

                db.add(
                    AuditLog(
                        action=action_name,
                        entity_type="calendar",
                        entity_id=remote_id,
                        detail_json=json.dumps(
                            {
                                "deadline_id": dl_id,
                                "event_role": role,
                                "due_date": ev["due_date"].isoformat(),
                                "summary": payload["summary"],
                                "payload_hash": p_hash,
                            }
                        ),
                    )
                )

    except httpx.RequestError as exc:
        _handle_sync_failure(db, conn, is_revoked=False, message=f"Network failure during calendar sync: {exc}")
    except _RevokedAuthError as exc:
        _handle_sync_failure(db, conn, is_revoked=True, message=str(exc))
    except _NetworkOrServerError as exc:
        _handle_sync_failure(db, conn, is_revoked=False, message=str(exc))

    conn.connection_status = "connected"
    conn.last_sync_at = _utcnow()
    conn.last_sync_status = "success"
    conn.last_error_message = None

    summary = {
        "status": "success",
        "created": created_count,
        "updated": updated_count,
        "deleted": deleted_count,
        "unchanged": unchanged_count,
        "skipped_provisional": skipped_provisional_count,
        "skipped_privacy_check": skipped_privacy_count,
        "synced_at": conn.last_sync_at.isoformat(),
    }
    db.add(
        AuditLog(
            action="calendar_sync_completed",
            entity_type="calendar",
            entity_id="google_calendar",
            detail_json=json.dumps(summary),
        )
    )
    db.commit()
    return {
        **summary,
        "connection": serialize_connection_status(db, conn),
    }


def list_calendar_audit_logs(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    logs = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "calendar")
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": log.id,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "detail": json.loads(log.detail_json) if log.detail_json else None,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]
