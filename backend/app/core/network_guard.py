from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import load_config

PROJECT_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_INDEX_HTML = PROJECT_ROOT / "frontend" / "index.html"

OutboundChannel = Literal["google_calendar", "local_lm_studio"]

ALLOWED_GOOGLE_HOSTS: frozenset[str] = frozenset(
    {
        "accounts.google.com",
        "oauth2.googleapis.com",
        "www.googleapis.com",
    }
)

ALLOWED_GOOGLE_PATH_PREFIXES: dict[str, tuple[str, ...]] = {
    "accounts.google.com": ("/o/oauth2/v2/auth",),
    "oauth2.googleapis.com": ("/token", "/revoke"),
    "www.googleapis.com": ("/calendar/v3/",),
}

ALLOWED_LOCAL_AI_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
ALLOWED_LOCAL_AI_PATH_PREFIXES: tuple[str, ...] = (
    "/v1/models",
    "/v1/chat/completions",
    "/v1/completions",
    "/v1/embeddings",
)

CLOUD_AI_ENDPOINT_MARKERS: tuple[str, ...] = (
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "aiplatform.googleapis.com",
    "api.cohere.ai",
    "api.mistral.ai",
    "api.groq.com",
    "openrouter.ai",
    "api.together.xyz",
    "bedrock-runtime.",
)
_CLOUD_AI_IMPORT_RE = re.compile(
    r"(?:^\s*(?:import|from)\s+(?:openai|anthropic|google\.generativeai|cohere|mistralai|groq)\b|"
    r"""["'](?:openai|anthropic|@anthropic-ai/|@google/generative-ai|cohere-ai|mistralai|groq-sdk)["'])""",
    re.MULTILINE,
)

TELEMETRY_ENDPOINT_MARKERS: tuple[str, ...] = (
    "google-analytics.com",
    "googletagmanager.com",
    "api.segment.io",
    "cdn.segment.com",
    "segment.io",
    "mixpanel.com",
    "posthog.com",
    "amplitude.com",
    "sentry.io",
    "datadoghq.com",
    "plausible.io",
    "hotjar.com",
    "clarity.ms",
    "fullstory.com",
)
_TELEMETRY_IMPORT_RE = re.compile(
    r"(?:^\s*(?:import|from)\s+(?:sentry_sdk|posthog|mixpanel|amplitude|segment)\b|"
    r"""["'](?:sentry-sdk|@sentry/|posthog-js|mixpanel-browser|@segment/)["'])""",
    re.MULTILINE,
)

EXTERNAL_ENDPOINTS_INVENTORY: list[dict[str, str]] = [
    {
        "id": "google_oauth_authorize",
        "host": "accounts.google.com",
        "endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
        "purpose": "Interactive user OAuth 2.0 consent (PKCE) in system browser only when explicitly triggered.",
        "trigger": "Explicit user click on Authorize Google Calendar",
    },
    {
        "id": "google_oauth_token",
        "host": "oauth2.googleapis.com",
        "endpoint": "https://oauth2.googleapis.com/token",
        "purpose": "Exchange OAuth authorization code or refresh token for short-lived access token.",
        "trigger": "OAuth callback or calendar sync when enabled & authorized",
    },
    {
        "id": "google_oauth_revoke",
        "host": "oauth2.googleapis.com",
        "endpoint": "https://oauth2.googleapis.com/revoke",
        "purpose": "Revoke Google Calendar OAuth token when user clicks Disconnect Account.",
        "trigger": "Explicit user click on Disconnect Account",
    },
    {
        "id": "google_calendar_events_v3",
        "host": "www.googleapis.com",
        "endpoint": "https://www.googleapis.com/calendar/v3/calendars/{calendarId}/events",
        "purpose": "Create, update, lookup, or delete sanitized deadline reminder events on selected Google Calendar.",
        "trigger": "Explicit user-triggered Sync Selected Deadlines action when enabled",
    },
]

HARD_FORBIDDEN_FIELDS: list[str] = [
    "Patent documents, PDFs, OCR text, and extracted chunks",
    "Attorney names, emails, phone numbers, and law firm details",
    "Quotation, approval, invoice, payment amounts, and FX rates",
    "Inventor names, applicant/ownership entities, and private deadline notes",
    "License/prosecution strategy notes and AI analyses",
]


class OutboundNetworkBlockedError(RuntimeError):
    """Raised whenever code attempts a non-allowlisted outbound network request."""


def _is_test_loopback_allowed(scheme: str, host: str) -> bool:
    return (
        os.environ.get("PPM_GCAL_TEST_MODE") == "1"
        and scheme in ("http", "https")
        and host in ("127.0.0.1", "localhost")
    )


def _validate_local_lm_studio_url(url: str, *, purpose: str, lm_studio_url: str | None = None) -> str:
    cfg_raw = (lm_studio_url or load_config().lm_studio_url or "").strip()
    cfg_parsed = urlparse(cfg_raw)
    cfg_scheme = (cfg_parsed.scheme or "").lower()
    cfg_host = (cfg_parsed.hostname or "").lower()
    cfg_port = cfg_parsed.port or (443 if cfg_scheme == "https" else 80)

    if cfg_scheme not in ("http", "https") or cfg_host not in ALLOWED_LOCAL_AI_HOSTS:
        raise OutboundNetworkBlockedError(
            f"Blocked local LM Studio request for {purpose}: configured lm_studio_url '{cfg_raw}' is not local loopback."
        )

    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    target_port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"

    if scheme not in ("http", "https") or host not in ALLOWED_LOCAL_AI_HOSTS:
        raise OutboundNetworkBlockedError(
            f"Blocked non-loopback LM Studio URL for {purpose}: {url}. Local AI must remain strictly on loopback."
        )
    if target_port != cfg_port:
        raise OutboundNetworkBlockedError(
            f"Blocked LM Studio port mismatch for {purpose}: expected port {cfg_port}, got {target_port}."
        )
    if not any(path.startswith(prefix) for prefix in ALLOWED_LOCAL_AI_PATH_PREFIXES):
        raise OutboundNetworkBlockedError(
            f"Blocked unauthorized LM Studio path '{path}' for {purpose}."
        )
    return url


def validate_outbound_url(
    url: str,
    *,
    purpose: str,
    channel: OutboundChannel = "google_calendar",
    lm_studio_url: str | None = None,
) -> str:
    """
    Central outbound URL allowlist:
    - 'google_calendar': allows ONLY official Google OAuth / Calendar v3 HTTPS URLs
      (or local loopback mock server ONLY during PPM_GCAL_TEST_MODE=1).
    - 'local_lm_studio': strictly local loopback host & configured port (/v1/* paths),
      completely independent of PPM_GCAL_TEST_MODE.
    """
    if channel == "local_lm_studio":
        return _validate_local_lm_studio_url(url, purpose=purpose, lm_studio_url=lm_studio_url)
    if channel != "google_calendar":
        raise OutboundNetworkBlockedError(f"Blocked unsupported outbound channel '{channel}' for {purpose}.")

    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    path = parsed.path or "/"

    if _is_test_loopback_allowed(scheme, host):
        return url

    if scheme != "https":
        raise OutboundNetworkBlockedError(
            f"Blocked non-HTTPS outbound URL for {purpose}: {url}"
        )
    if host not in ALLOWED_GOOGLE_HOSTS:
        raise OutboundNetworkBlockedError(
            f"Blocked outbound request to unauthorized host '{host}' for {purpose}. "
            f"Only explicitly allowlisted Google OAuth/Calendar hosts may be contacted when enabled."
        )
    allowed_prefixes = ALLOWED_GOOGLE_PATH_PREFIXES.get(host, ())
    if not any(path.startswith(prefix) for prefix in allowed_prefixes):
        raise OutboundNetworkBlockedError(
            f"Blocked outbound request to unauthorized path '{path}' on '{host}' for {purpose}."
        )
    return url


def guarded_http_request(
    method: str,
    url: str,
    *,
    purpose: str,
    channel: OutboundChannel = "google_calendar",
    lm_studio_url: str | None = None,
    timeout: float = 15.0,
    **kwargs: Any,
) -> httpx.Response:
    """Centralized outbound HTTP gateway enforcing URL allowlist and no automatic redirects."""
    validated_url = validate_outbound_url(
        url, purpose=purpose, channel=channel, lm_studio_url=lm_studio_url
    )
    headers = dict(kwargs.pop("headers", {}) or {})
    headers.setdefault("User-Agent", "PatentPortfolioManager/0.6 (Local)")
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        return client.request(method=method.upper(), url=validated_url, headers=headers, **kwargs)


def _iter_scannable_app_files(root: Path) -> list[Path]:
    files: list[Path] = []
    backend_app = root / "backend" / "app"
    if backend_app.exists():
        for p in sorted(backend_app.rglob("*.py")):
            if p.name == "network_guard.py":
                continue
            files.append(p)
    pyproject = root / "backend" / "pyproject.toml"
    if pyproject.exists():
        files.append(pyproject)

    frontend_src = root / "frontend" / "src"
    if frontend_src.exists():
        for pat in ("*.ts", "*.tsx"):
            for p in sorted(frontend_src.rglob(pat)):
                files.append(p)
    for rel in ("frontend/index.html", "frontend/package.json"):
        p = root / rel
        if p.exists():
            files.append(p)

    tauri_src = root / "src-tauri" / "src"
    if tauri_src.exists():
        for p in sorted(tauri_src.rglob("*.rs")):
            files.append(p)
    for rel in (
        "src-tauri/Cargo.toml",
        "src-tauri/tauri.conf.json",
        "src-tauri/capabilities/default.json",
        "src-tauri/fallback/index.html",
    ):
        p = root / rel
        if p.exists():
            files.append(p)
    return files


def scan_cloud_ai_indicators(
    project_root: Path | None = None,
    lm_studio_url: str | None = None,
) -> tuple[bool, list[str]]:
    root = project_root or PROJECT_ROOT
    findings: list[str] = []

    cfg_raw = lm_studio_url if lm_studio_url is not None else load_config().lm_studio_url
    cfg_host = (urlparse(cfg_raw.strip()).hostname or "").lower()
    if cfg_host and cfg_host not in ALLOWED_LOCAL_AI_HOSTS:
        findings.append(f"config.lm_studio_url points to non-loopback host '{cfg_host}'")

    for fpath in _iter_scannable_app_files(root):
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        lower = text.lower()
        rel = fpath.relative_to(root).as_posix()
        for marker in CLOUD_AI_ENDPOINT_MARKERS:
            if marker in lower:
                findings.append(f"{rel}: matched cloud AI endpoint '{marker}'")
        if _CLOUD_AI_IMPORT_RE.search(text):
            findings.append(f"{rel}: matched cloud AI SDK reference")

    return len(findings) > 0, findings


def scan_telemetry_and_analytics_indicators(project_root: Path | None = None) -> tuple[bool, list[str]]:
    root = project_root or PROJECT_ROOT
    findings: list[str] = []

    for fpath in _iter_scannable_app_files(root):
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        lower = text.lower()
        rel = fpath.relative_to(root).as_posix()
        for marker in TELEMETRY_ENDPOINT_MARKERS:
            if marker in lower:
                findings.append(f"{rel}: matched telemetry/analytics endpoint '{marker}'")
        if _TELEMETRY_IMPORT_RE.search(text):
            findings.append(f"{rel}: matched telemetry/analytics SDK reference")

    return len(findings) > 0, findings


def _check_frontend_external_assets(project_root: Path | None = None) -> tuple[bool, list[str]]:
    index_path = (project_root / "frontend" / "index.html") if project_root else FRONTEND_INDEX_HTML
    if not index_path.exists():
        return False, []
    html = index_path.read_text(encoding="utf-8", errors="ignore")
    matches = re.findall(r"""(?:src|href)\s*=\s*["'](https?://[^"']+)["']""", html, flags=re.IGNORECASE)
    return len(matches) > 0, matches


def run_outbound_network_audit(db: Session) -> dict[str, Any]:
    """Produce a verifiable audit report of all Phase 4 external connections and privacy guarantees."""
    from app.models.calendar import CalendarConnection, CalendarEventMapping
    from app.models.documents_system import AuditLog

    cfg = load_config()
    conn = db.execute(select(CalendarConnection).limit(1)).scalar_one_or_none()
    is_enabled = bool(conn.is_enabled) if conn else False
    conn_status = conn.connection_status if conn else "disconnected"
    calendar_active = bool(is_enabled and conn_status in ("connected", "pending_auth"))

    external_cdn_present, cdn_refs = _check_frontend_external_assets()
    cloud_ai_present, cloud_ai_findings = scan_cloud_ai_indicators(lm_studio_url=cfg.lm_studio_url)
    telemetry_present, telemetry_findings = scan_telemetry_and_analytics_indicators()

    endpoints = [
        {**ep, "active": calendar_active}
        for ep in EXTERNAL_ENDPOINTS_INVENTORY
    ]

    disclosed_fields: list[str] = [
        "Verification prefix ([VERIFIED] or [PROVISIONAL - UNVERIFIED])",
        "Category prefix ([STATUTORY - NON-EXTENDABLE] / [STATUTORY DEADLINE] / [STATUTORY ANNUITY] / [INTERNAL REMINDER])",
        "Family internal ref (e.g. PF-001) & Jurisdiction code (e.g. USPTO)",
        "Internal Deadline ID (DL#<id>) & Event Role",
        "Due date (all-day date) & configured reminder dates/offsets",
    ]
    if conn and conn.include_deadline_title:
        disclosed_fields.append("Deadline title (explicitly authorized by user)")
    if conn and conn.include_application_number:
        disclosed_fields.append("Patent application number (explicitly authorized by user)")
    if conn and conn.include_patent_title:
        disclosed_fields.append("Patent application / family title (explicitly authorized by user)")

    redacted_optional_fields: list[str] = []
    if not (conn and conn.include_deadline_title):
        redacted_optional_fields.append("Deadline title (redacted by default)")
    if not (conn and conn.include_application_number):
        redacted_optional_fields.append("Patent application number (redacted by default)")
    if not (conn and conn.include_patent_title):
        redacted_optional_fields.append("Patent application / family title (redacted by default)")
    if not (conn and conn.allow_provisional_sync):
        redacted_optional_fields.append("Provisional / AI-generated / unverified deadlines (blocked by default)")

    recent_logs = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "calendar")
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(10)
        )
        .scalars()
        .all()
    )
    synced_event_count = db.execute(
        select(CalendarEventMapping).where(CalendarEventMapping.sync_status == "synced")
    ).scalars().all()

    return {
        "local_only_by_default": True,
        "calendar_sync_enabled": is_enabled,
        "calendar_connection_status": conn_status,
        "outbound_network_possible_now": calendar_active,
        "cloud_ai_present": cloud_ai_present,
        "cloud_ai_findings": cloud_ai_findings,
        "telemetry_or_analytics_present": telemetry_present,
        "telemetry_findings": telemetry_findings,
        "external_cdn_assets_present": external_cdn_present,
        "external_cdn_refs": cdn_refs,
        "test_loopback_mode": os.environ.get("PPM_GCAL_TEST_MODE") == "1",
        "allowed_hosts": sorted(ALLOWED_GOOGLE_HOSTS),
        "endpoints": endpoints,
        "local_ai_channel_policy": {
            "channel": "local_lm_studio",
            "configured_lm_studio_url": cfg.lm_studio_url,
            "allowed_hosts": sorted(ALLOWED_LOCAL_AI_HOSTS),
            "allowed_path_prefixes": list(ALLOWED_LOCAL_AI_PATH_PREFIXES),
            "requires_explicit_user_permission": True,
            "active_in_phase4": False,
            "phase5_local_ai_enabled": bool(cfg.ai_enabled),
            "configured_model": cfg.ai_selected_model,
            "uses_httpx_via_network_guard": True,
            "openai_sdk_installed": False,
            "isolated_from_gcal_test_mode": True,
        },
        "currently_authorized_fields": disclosed_fields,
        "currently_redacted_or_blocked": redacted_optional_fields,
        "hard_forbidden_fields": HARD_FORBIDDEN_FIELDS,
        "active_synced_event_count": len(synced_event_count),
        "recent_calendar_audit_events": [
            {
                "id": log.id,
                "action": log.action,
                "entity_id": log.entity_id,
                "detail_json": log.detail_json,
                "created_at": log.created_at.isoformat(),
            }
            for log in recent_logs
        ],
    }
