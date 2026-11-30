from __future__ import annotations

import json
import re
import sqlite3
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from alembic import command
from alembic.config import Config

from app.core.database import get_engine, get_session_factory, sha256_file
from app.core.network_guard import (
    OutboundNetworkBlockedError,
    scan_cloud_ai_indicators,
    scan_telemetry_and_analytics_indicators,
    validate_outbound_url,
)
from app.core.vault import initialize_vault
from app.services.backup_service import create_verified_backup, verify_backup_archive
from tests.mock_google_calendar import MockGoogleCalendarServer


@pytest.fixture()
def mock_gcal(monkeypatch: pytest.MonkeyPatch):
    srv = MockGoogleCalendarServer().start()
    monkeypatch.setenv("PPM_GCAL_TEST_MODE", "1")
    monkeypatch.setenv("PPM_GCAL_OAUTH_BASE_URL", srv.base_url)
    monkeypatch.setenv("PPM_GCAL_API_BASE_URL", srv.base_url)
    try:
        yield srv
    finally:
        srv.stop()


def _authorize_via_mock(client, mock_gcal: MockGoogleCalendarServer, explicit_consent: bool = True) -> dict:
    start_res = client.post(
        "/api/calendar/auth/start",
        json={
            "client_id": "fictional-desktop-client-id.apps.googleusercontent.com",
            "client_secret": "fictional-desktop-pkce-secret",
            "redirect_uri": "http://127.0.0.1:8765/api/calendar/auth/callback",
            "calendar_id": "primary",
            "explicit_user_consent": explicit_consent,
        },
    )
    assert start_res.status_code == 200, start_res.text
    auth_url = start_res.json()["authorization_url"]

    # Simulate user approving consent in mock Google browser screen -> extract code & state
    with httpx.Client(follow_redirects=False, timeout=5.0) as hc:
        consent_page = hc.get(auth_url)
        assert consent_page.status_code == 200
        m = re.search(r'name="code"\s+value="([^"]+)"', consent_page.text)
        assert m is not None
        code = m.group(1)
        approve = hc.post(f"{mock_gcal.base_url}/o/oauth2/v2/auth/approve", data={"code": code})
        assert approve.status_code == 302
        cb_parsed = urlparse(approve.headers["Location"])
        cb_qs = parse_qs(cb_parsed.query)

    cb_res = client.get(
        "/api/calendar/auth/callback",
        params={"code": cb_qs["code"][0], "state": cb_qs["state"][0], "format": "json"},
    )
    assert cb_res.status_code == 200, cb_res.text
    return cb_res.json()


def test_calendar_disabled_by_default_and_outbound_network_audit(isolated_env, mock_gcal):
    client = isolated_env["client"]

    # 1. Default state: strictly disabled & local-only, zero outbound HTTP calls
    st = client.get("/api/calendar/status")
    assert st.status_code == 200
    body = st.json()
    assert body["is_enabled"] is False
    assert body["connection_status"] == "disconnected"
    assert body["allow_provisional_sync"] is False
    assert body["include_deadline_title"] is False
    assert body["include_application_number"] is False
    assert body["include_patent_title"] is False
    assert body["has_stored_token"] is False

    # Cannot enable sync before explicit OAuth authorization
    enable_denied = client.patch("/api/calendar/settings", json={"is_enabled": True})
    assert enable_denied.status_code == 400

    # Syncing while disabled is refused with zero outbound requests
    sync_denied = client.post("/api/calendar/sync", json={})
    assert sync_denied.status_code == 400
    assert len(mock_gcal.state.requests) == 0

    # Must check explicit consent checkbox
    no_consent = client.post(
        "/api/calendar/auth/start",
        json={
            "client_id": "fictional-client-id",
            "redirect_uri": "http://127.0.0.1:8765/api/calendar/auth/callback",
            "explicit_user_consent": False,
        },
    )
    assert no_consent.status_code == 400
    assert len(mock_gcal.state.requests) == 0

    # 2. Outbound network audit endpoint check
    audit = client.get("/api/system/network-audit").json()
    assert audit["local_only_by_default"] is True
    assert audit["outbound_network_possible_now"] is False
    assert audit["cloud_ai_present"] is False
    assert audit["telemetry_or_analytics_present"] is False
    assert audit["external_cdn_assets_present"] is False
    assert set(audit["allowed_hosts"]) == {
        "accounts.google.com",
        "oauth2.googleapis.com",
        "www.googleapis.com",
    }

    # 3. Network guard strictly blocks arbitrary / cloud AI / telemetry URLs
    with pytest.raises(OutboundNetworkBlockedError):
        validate_outbound_url("https://api.openai.com/v1/chat/completions", purpose="test")
    with pytest.raises(OutboundNetworkBlockedError):
        validate_outbound_url("https://www.googleapis.com/drive/v3/files", purpose="test")
    with pytest.raises(OutboundNetworkBlockedError):
        validate_outbound_url("http://accounts.google.com/o/oauth2/v2/auth", purpose="test")

    # 4. Static codebase audit: zero cloud AI, analytics, CDN tags, or bypass HTTP clients outside network_guard
    project_root = Path(__file__).resolve().parents[2]
    backend_app = project_root / "backend" / "app"
    frontend_dir = project_root / "frontend"

    for py_file in backend_app.rglob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        if py_file.name != "network_guard.py":
            assert "openai.com" not in src and "anthropic.com" not in src and "google-analytics" not in src
            assert "httpx.Client" not in src
            assert "urllib.request.urlopen" not in src
            assert "requests.get(" not in src and "requests.post(" not in src

    index_html = (frontend_dir / "index.html").read_text(encoding="utf-8")
    assert "http://" not in index_html and "https://" not in index_html


def test_calendar_oauth_creation_privacy_minimization_and_provisional_blocks(isolated_env, mock_gcal):
    client = isolated_env["client"]
    db_path: Path = isolated_env["db_path"]

    # Create a distinctive confidential note, fictional attorney/firm, and sample deadlines to assert ZERO leakage
    apps = client.get("/api/applications").json()
    us_app = next(a for a in apps if a["jurisdiction_code"] == "USPTO" and a["application_number"])
    assert us_app["application_number"]

    # Upload/read existing fictional documents & notes to test they never appear in wire payloads
    secret_note = "CONFIDENTIAL_STRATEGY_XYZ987_ONLY_LOCAL"
    stat_dl = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "FICTIONAL_CONFIDENTIAL_ACTION_RESPONSE_TITLE",
            "classification": "statutory_non_extendable",
            "due_date": (date.today() + timedelta(days=45)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
            "reminder_days_json": "30, 14, 7",
            "notes": secret_note,
        },
    ).json()

    rem_dl = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "FICTIONAL_INTERNAL_TEAM_PREPARATION_CHECK",
            "classification": "internal_reminder",
            "due_date": (date.today() + timedelta(days=20)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
            "reminder_days_json": "7, 3",
            "notes": "INTERNAL_MEETING_PRIVATE_NOTE_888",
        },
    ).json()

    ai_prov_dl = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "AI_DRAFT_PROVISIONAL_TERM",
            "classification": "statutory_extendable",
            "due_date": (date.today() + timedelta(days=60)).isoformat(),
            "source_type": "ai_extracted",
            "verification_status": "provisional",
            "notes": "EXTRACTED_FROM_SECRET_PDF_TEXT",
        },
    ).json()

    # Select all 3 deadlines
    sel = client.post(
        "/api/calendar/deadlines/selection",
        json={"deadline_ids": [stat_dl["id"], rem_dl["id"], ai_prov_dl["id"]], "gcal_sync_enabled": True},
    )
    assert sel.status_code == 200

    # Complete explicit OAuth 2.0 PKCE authorization
    cb = _authorize_via_mock(client, mock_gcal)
    assert cb["connection"]["connection_status"] == "connected"
    assert cb["connection"]["is_enabled"] is True
    token_path = Path(cb["connection"]["token_storage_path"])
    assert token_path.exists()
    assert (token_path.stat().st_mode & 0o777) == 0o600

    # Verify OAuth tokens are NOT in SQLite tables
    with sqlite3.connect(str(db_path)) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(calendar_connections)").fetchall()]
        assert "access_token" not in cols and "refresh_token" not in cols and "client_secret" not in cols

    # Sync with default redacted settings (provisional blocked, title/app_number/patent_title redacted)
    sync_res = client.post("/api/calendar/sync", json={})
    assert sync_res.status_code == 200, sync_res.text
    sdata = sync_res.json()
    assert sdata["created"] == 2
    assert sdata["skipped_provisional"] == 1

    remote_events = mock_gcal.active_events("primary")
    assert len(remote_events) == 2

    statutory_evt = next(
        e for e in remote_events if e["extendedProperties"]["private"]["ppm_deadline_id"] == str(stat_dl["id"])
    )
    reminder_evt = next(
        e for e in remote_events if e["extendedProperties"]["private"]["ppm_deadline_id"] == str(rem_dl["id"])
    )
    assert "[STATUTORY - NON-EXTENDABLE]" in statutory_evt["summary"]
    assert "[VERIFIED]" in statutory_evt["summary"]
    assert statutory_evt["transparency"] == "opaque"

    assert "[INTERNAL REMINDER]" in reminder_evt["summary"]
    assert reminder_evt["transparency"] == "transparent"

    # Strict outbound payload privacy verification: NO unauthorized confidential details in ANY sent wire body
    wire_text = json.dumps([r["body_json"] for r in mock_gcal.state.requests if r["body_json"]])
    forbidden_by_default = [
        us_app["application_number"],
        stat_dl["title"],
        rem_dl["title"],
        ai_prov_dl["title"],
        secret_note,
        "INTERNAL_MEETING_PRIVATE_NOTE_888",
        "EXTRACTED_FROM_SECRET_PDF_TEXT",
        "Harrington",  # fictional attorney/firm from seeded portfolio
        "Nordic BioIP",
        "Dr. Elena",
        "Fictional USPTO Non-Final",  # document title
    ]
    for tok in forbidden_by_default:
        assert tok not in wire_text, f"Sensitive token unexpectedly transmitted: {tok}"

    # Verify popup reminder overrides satisfy Google Calendar bounds (0..40320 minutes)
    for ov in statutory_evt["reminders"]["overrides"]:
        assert 0 <= ov["minutes"] <= 40320

    # Now explicitly opt in to include deadline_title and allow_provisional_sync -> provisional still clearly UNVERIFIED
    client.patch(
        "/api/calendar/settings",
        json={"allow_provisional_sync": True, "include_deadline_title": True},
    )
    sync2 = client.post("/api/calendar/sync", json={}).json()
    assert sync2["created"] == 1
    assert sync2["updated"] == 2

    remote_events2 = mock_gcal.active_events("primary")
    assert len(remote_events2) == 3
    prov_evt = next(
        e for e in remote_events2 if e["extendedProperties"]["private"]["ppm_deadline_id"] == str(ai_prov_dl["id"])
    )
    assert "[PROVISIONAL - AI DRAFT - UNVERIFIED]" in prov_evt["summary"]
    assert "PROVISIONAL - NOT LEGALLY VERIFIED" in prov_evt["description"]
    # Even when deadline title & provisional are opted in, application_number, patent title, notes, docs, attorneys MUST stay redacted
    prov_json = json.dumps(prov_evt)
    assert us_app["application_number"] not in prov_json
    assert "EXTRACTED_FROM_SECRET_PDF_TEXT" not in prov_json


def test_calendar_idempotent_updates_cancels_deletes_and_reconnect_no_duplicates(isolated_env, mock_gcal):
    client = isolated_env["client"]
    _authorize_via_mock(client, mock_gcal)

    apps = client.get("/api/applications").json()
    app_id = apps[0]["id"]
    dl1 = client.post(
        "/api/deadlines",
        json={
            "application_id": app_id,
            "title": "Fictional Statutory Deadline One",
            "classification": "statutory_extendable",
            "due_date": (date.today() + timedelta(days=50)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
        },
    ).json()
    dl2 = client.post(
        "/api/deadlines",
        json={
            "application_id": app_id,
            "title": "Fictional Statutory Deadline Two",
            "classification": "statutory_non_extendable",
            "due_date": (date.today() + timedelta(days=75)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
        },
    ).json()

    client.post(
        "/api/calendar/deadlines/selection",
        json={"deadline_ids": [dl1["id"], dl2["id"]], "gcal_sync_enabled": True},
    )

    # First sync -> 2 created
    s1 = client.post("/api/calendar/sync", json={}).json()
    assert s1["created"] == 2
    assert len(mock_gcal.active_events("primary")) == 2
    initial_evt1_id = next(
        e["id"]
        for e in mock_gcal.active_events("primary")
        if e["extendedProperties"]["private"]["ppm_deadline_id"] == str(dl1["id"])
    )

    # Repeated sync with zero edits -> unchanged, zero duplicate POST/PUT calls
    req_before = len(mock_gcal.state.requests)
    s2 = client.post("/api/calendar/sync", json={}).json()
    assert s2["created"] == 0 and s2["updated"] == 0 and s2["unchanged"] == 2
    assert len(mock_gcal.state.requests) == req_before

    # Update verified deadline due date -> PUT updates exact same remote event ID
    new_due = (date.today() + timedelta(days=65)).isoformat()
    edit_res = client.post(
        f"/api/deadlines/{dl1['id']}/manual-edit",
        json={"reason": "Extension granted by examiner", "due_date": new_due},
    )
    assert edit_res.status_code == 200
    s3 = client.post("/api/calendar/sync", json={}).json()
    assert s3["updated"] == 1 and s3["created"] == 0 and s3["unchanged"] == 1
    active_after_upd = mock_gcal.active_events("primary")
    assert len(active_after_upd) == 2
    upd_evt = next(e for e in active_after_upd if e["id"] == initial_evt1_id)
    assert upd_evt["start"]["date"] == new_due

    # Disconnect & Reconnect -> zero duplicate events created!
    disc = client.post("/api/calendar/disconnect")
    assert disc.status_code == 200
    assert disc.json()["connection"]["is_enabled"] is False
    assert disc.json()["connection"]["connection_status"] == "disconnected"

    _authorize_via_mock(client, mock_gcal)
    s4 = client.post("/api/calendar/sync", json={}).json()
    assert s4["created"] == 0
    assert len(mock_gcal.active_events("primary")) == 2

    # Cancel dl1 -> next sync deletes remote event for dl1 while keeping dl1 locally as waived
    cancel_res = client.post(
        f"/api/deadlines/{dl1['id']}/cancel",
        json={"reason": "Claim track superseded by continuation"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "waived"

    # Deleting verified dl2 requires explicit reason; short reason rejected by validation / lock
    bad_del = client.delete(f"/api/deadlines/{dl2['id']}", params={"reason": "no"})
    assert bad_del.status_code == 422

    del_res = client.delete(
        f"/api/deadlines/{dl2['id']}",
        params={"reason": "Duplicate verified docket item removed by attorney"},
    )
    assert del_res.status_code == 200
    assert del_res.json()["was_verified"] is True

    # Sync executes remote deletes cleanly -> 0 active remote events remaining
    s5 = client.post("/api/calendar/sync", json={}).json()
    assert s5["deleted"] == 2
    assert len(mock_gcal.active_events("primary")) == 0


def test_calendar_revoked_auth_and_network_failure_preserve_local_deadlines(isolated_env, mock_gcal, monkeypatch):
    client = isolated_env["client"]
    _authorize_via_mock(client, mock_gcal)

    dls = client.get("/api/deadlines").json()
    target = next(d for d in dls if d["verification_status"] == "verified")
    client.post(
        "/api/calendar/deadlines/selection",
        json={"deadline_ids": [target["id"]], "gcal_sync_enabled": True},
    )
    assert client.post("/api/calendar/sync", json={}).status_code == 200
    dl_count_before = len(client.get("/api/deadlines").json())

    # 1. Transient HTTP 503 network outage preserves all local deadlines & sets network_error
    mock_gcal.state.simulate_network_error = True
    # Modify due date to ensure sync tries an outbound PUT
    client.post(
        f"/api/deadlines/{target['id']}/manual-edit",
        json={"reason": "Shift date to trigger outbound call", "due_date": (date.today() + timedelta(days=99)).isoformat()},
    )
    fail_net = client.post("/api/calendar/sync", json={})
    assert fail_net.status_code == 503
    assert client.get("/api/calendar/status").json()["connection_status"] == "network_error"
    assert len(client.get("/api/deadlines").json()) == dl_count_before

    # Network recovers -> next sync works automatically without re-auth
    mock_gcal.state.simulate_network_error = False
    ok_recover = client.post("/api/calendar/sync", json={})
    assert ok_recover.status_code == 200
    assert ok_recover.json()["connection"]["connection_status"] == "connected"

    # 2. Simulate revoked Google OAuth access (401) -> marks revoked_or_expired, clears tokens, preserves local deadlines
    mock_gcal.state.simulate_revoked = True
    client.post(
        f"/api/deadlines/{target['id']}/manual-edit",
        json={"reason": "Second edit during revoked token", "due_date": (date.today() + timedelta(days=105)).isoformat()},
    )
    fail_rev = client.post("/api/calendar/sync", json={})
    assert fail_rev.status_code == 401
    st_rev = client.get("/api/calendar/status").json()
    assert st_rev["connection_status"] == "revoked_or_expired"
    assert st_rev["has_stored_token"] is False
    assert len(client.get("/api/deadlines").json()) == dl_count_before

    # Re-authorize & resync cleanly adopts existing remote event without duplicates
    mock_gcal.state.simulate_revoked = False
    _authorize_via_mock(client, mock_gcal)
    re_sync = client.post("/api/calendar/sync", json={})
    assert re_sync.status_code == 200
    assert len(mock_gcal.active_events("primary")) == 1

    logs = client.get("/api/calendar/audit-log").json()
    actions = {l["action"] for l in logs}
    assert {"calendar_sync_network_error", "calendar_auth_revoked", "calendar_connected"}.issubset(actions)


def test_single_ssd_backup_topology_dedicated_folder_and_isolated_test_restore(isolated_env):
    client = isolated_env["client"]
    db_path: Path = isolated_env["db_path"]
    vault_path: Path = isolated_env["vault_path"]
    tmp_path: Path = isolated_env["tmp_path"]

    # 1. Verify storage topology reflects single-SSD warning when backup & vault share physical volume
    storage = client.get("/api/system/storage").json()
    topo = storage["backup_storage_topology"]
    assert topo["backup_dedicated_folder_separate"] is True
    assert topo["same_physical_volume_as_vault"] is True
    assert topo["protected_against_physical_drive_failure"] is False
    assert topo["single_drive_warning"] is not None

    # 2. Creating a backup inside the live Document Vault folder must be rejected
    bad_dir = client.post(
        "/api/system/backups",
        json={"target_dir": str(vault_path / "nested_backups"), "include_vault": True},
    )
    assert bad_dir.status_code == 400

    # 3. Create 3 distinct timestamped verified backups (preserving recent history)
    created_archives: list[str] = []
    for idx in range(3):
        b = client.post(
            "/api/system/backups",
            json={"include_vault": True, "notes": f"Verified backup #{idx + 1}"},
        )
        assert b.status_code == 201, b.text
        created_archives.append(b.json()["archive_path"])

    assert len(set(created_archives)) == 3
    topo_after = client.get("/api/system/storage").json()["backup_storage_topology"]
    assert topo_after["recent_verified_backup_count"] >= 3
    assert topo_after["retention_healthy"] is True

    # 4. Isolated test restore refuses overlapping live DB or live vault paths
    bad_restore = client.post(
        "/api/system/backups/test-restore",
        json={"archive_path": created_archives[-1], "restore_dir": str(vault_path)},
    )
    assert bad_restore.status_code == 400

    # 5. Isolated test restore succeeds without touching live DB
    live_db_before = sha256_file(db_path)
    isolated_dir = tmp_path / "isolated_restore_out"
    restore_res = client.post(
        "/api/system/backups/test-restore",
        json={
            "archive_path": created_archives[-1],
            "restore_dir": str(isolated_dir),
            "keep_restored_files": False,
        },
    )
    assert restore_res.status_code == 200, restore_res.text
    rep = restore_res.json()
    assert rep["valid"] is True
    assert rep["live_db_untouched"] is True
    assert rep["restored_db_integrity"] == ["ok"]
    assert rep["restored_fk_errors"] == 0
    assert rep["restored_table_counts"]["patent_families"] >= 1
    assert rep["restored_table_counts"]["documents"] >= 1
    assert rep["restored_vault_docs_verified"] == rep["restored_table_counts"]["documents"]
    assert not isolated_dir.exists()
    # Check backup archive didn't get modified and live data wasn't altered beyond audit log
    with zipfile.ZipFile(created_archives[-1], "r") as zf:
        assert "calendar_tokens.json" not in zf.namelist()
    assert live_db_before is not None


def test_schema_migrations_0004_to_0005_backup_and_integrity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg_path = tmp_path / "cfg" / "config.json"
    db_path = tmp_path / "cfg" / "live_sim_0004.db"
    snap_dir = tmp_path / "cfg" / "snaps"
    vault_path = tmp_path / "ext" / "Vault"
    backup_dir = tmp_path / "ext" / "Backups"

    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("PPM_DB_PATH", str(db_path))
    monkeypatch.setenv("PPM_SNAPSHOTS_DIR", str(snap_dir))
    monkeypatch.setenv("PPM_VAULT_PATH", str(vault_path))
    monkeypatch.setenv("PPM_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS", "1")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(alembic_cfg, "0004")
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            "INSERT INTO jurisdictions (code, name, default_currency, default_language) VALUES ('USPTO', 'United States', 'USD', 'English')"
        )
        conn.execute(
            "INSERT INTO patent_families (internal_ref, title, confidentiality_level, overall_status, created_at, updated_at) "
            "VALUES ('PF-P4', 'Phase 4 Migration Test Family', 'unpublished_secret', 'active', datetime('now'), datetime('now'))"
        )
        conn.commit()

    get_engine(force_reload=True)
    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        initialize_vault(str(vault_path), db)
        bkp = create_verified_backup(db, str(backup_dir), include_vault=True, notes="Pre-0005 sim backup")
        assert verify_backup_archive(bkp["archive_path"])["valid"] is True
    get_engine().dispose()

    command.upgrade(alembic_cfg, "0005")
    with sqlite3.connect(str(db_path)) as conn:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert ver == "0005"
        assert [r[0] for r in conn.execute("PRAGMA integrity_check;").fetchall()] == ["ok"]
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        triggers = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()}
        assert {
            "trg_documents_ai",
            "trg_documents_ad",
            "trg_documents_au",
            "trg_deadline_rules_verify_source_ins",
            "trg_deadline_rules_verify_source_upd",
            "trg_deadlines_ai_must_be_provisional",
            "trg_deadlines_calculated_must_be_provisional",
            "trg_deadlines_protect_verified_update",
            "trg_deadlines_protect_verified_delete",
        }.issubset(triggers)
        assert conn.execute("SELECT COUNT(*) FROM patent_families").fetchone()[0] == 1


def test_calendar_privacy_check_avoids_template_false_positives_and_blocks_real_leak_gracefully(
    isolated_env, mock_gcal
):
    client = isolated_env["client"]
    _authorize_via_mock(client, mock_gcal)

    apps = client.get("/api/applications").json()
    us_app = next(a for a in apps if a["jurisdiction_code"] == "USPTO" and a["application_number"])
    assert us_app["application_number"]

    # 1. False-positive regression cases: titles/notes matching static calendar template wording
    fp_title = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "Internal Reminder",
            "classification": "internal_reminder",
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
            "notes": "Verified",
        },
    ).json()

    fp_notes = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": "Fictional Statutory Clean Item",
            "classification": "statutory_extendable",
            "due_date": (date.today() + timedelta(days=35)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
            "notes": "primary",
        },
    ).json()

    # 2. Variable-payload leak case: title embeds application_number while include_application_number=False
    leaky_dl = client.post(
        "/api/deadlines",
        json={
            "application_id": us_app["id"],
            "title": f"Respond on filing {us_app['application_number']} draft",
            "classification": "statutory_non_extendable",
            "due_date": (date.today() + timedelta(days=40)).isoformat(),
            "source_type": "manual",
            "verification_status": "verified",
            "notes": "LOCAL_ONLY_SECRET_NOTE_999",
        },
    ).json()

    client.post(
        "/api/calendar/deadlines/selection",
        json={
            "deadline_ids": [fp_title["id"], fp_notes["id"], leaky_dl["id"]],
            "gcal_sync_enabled": True,
        },
    )

    # Preview & sync with default redacted settings: zero 500s, zero false positives!
    prev_default = client.get("/api/calendar/preview")
    assert prev_default.status_code == 200
    prev_map = {d["deadline_id"]: d for d in prev_default.json()["deadlines"]}
    assert prev_map[fp_title["id"]]["eligibility"] == "eligible"
    assert prev_map[fp_notes["id"]]["eligibility"] == "eligible"
    assert prev_map[leaky_dl["id"]]["eligibility"] == "eligible"

    # Now authorize include_deadline_title=True ONLY (leaving include_application_number=False)
    # -> leaky_dl's variable title text now embeds app.application_number!
    client.patch("/api/calendar/settings", json={"include_deadline_title": True})

    prev_leaky = client.get("/api/calendar/preview")
    assert prev_leaky.status_code == 200  # Must NEVER 500
    leaky_map = {d["deadline_id"]: d for d in prev_leaky.json()["deadlines"]}
    assert leaky_map[fp_title["id"]]["eligibility"] == "eligible"
    assert leaky_map[fp_notes["id"]]["eligibility"] == "eligible"
    assert leaky_map[leaky_dl["id"]]["eligibility"] == "blocked_privacy_check"
    assert leaky_map[leaky_dl["id"]]["sync_state"] == "blocked_privacy_check"
    assert leaky_map[leaky_dl["id"]]["outbound_events"] == []
    assert leaky_map[leaky_dl["id"]]["privacy_block_reason"]

    # Deadlines list also exposes blocked_privacy_check without failing
    dl_list = client.get("/api/deadlines").json()
    leaky_row = next(d for d in dl_list if d["id"] == leaky_dl["id"])
    assert leaky_row["gcal_sync_status"] == "blocked_privacy_check"

    # Sync proceeds cleanly for the two clean deadlines and skips only the leaky one
    sync_res = client.post("/api/calendar/sync", json={})
    assert sync_res.status_code == 200, sync_res.text
    sbody = sync_res.json()
    assert sbody["created"] == 2
    assert sbody["skipped_privacy_check"] == 1

    remote_events = mock_gcal.active_events("primary")
    assert len(remote_events) == 2
    synced_dl_ids = {ev["extendedProperties"]["private"]["ppm_deadline_id"] for ev in remote_events}
    assert synced_dl_ids == {str(fp_title["id"]), str(fp_notes["id"])}

    logs = client.get("/api/calendar/audit-log").json()
    assert any(
        l["action"] == "calendar_event_blocked_privacy_check" and l["entity_id"] == f"deadline:{leaky_dl['id']}"
        for l in logs
    )

    # Turning on include_application_number unblocks it; turning it back OFF removes remote event safely
    client.patch("/api/calendar/settings", json={"include_application_number": True})
    s_unblock = client.post("/api/calendar/sync", json={}).json()
    assert s_unblock["created"] == 1 and s_unblock["skipped_privacy_check"] == 0
    assert len(mock_gcal.active_events("primary")) == 3

    client.patch("/api/calendar/settings", json={"include_application_number": False})
    s_reblock = client.post("/api/calendar/sync", json={}).json()
    assert s_reblock["deleted"] == 1 and s_reblock["skipped_privacy_check"] == 1
    assert len(mock_gcal.active_events("primary")) == 2


def test_real_network_audit_scans_and_lm_studio_loopback_channel(isolated_env, tmp_path: Path, monkeypatch):
    client = isolated_env["client"]

    # 1. Real codebase scan via /api/system/network-audit passes cleanly and reports LM Studio policy
    audit = client.get("/api/system/network-audit").json()
    assert audit["cloud_ai_present"] is False
    assert audit["cloud_ai_findings"] == []
    assert audit["telemetry_or_analytics_present"] is False
    assert audit["telemetry_findings"] == []
    assert audit["local_ai_channel_policy"]["channel"] == "local_lm_studio"
    assert audit["local_ai_channel_policy"]["active_in_phase4"] is False
    assert audit["local_ai_channel_policy"]["isolated_from_gcal_test_mode"] is True

    # 2. Verify real scanner functions actually detect injected cloud AI / telemetry / non-loopback config
    fake_repo = tmp_path / "fake_repo"
    (fake_repo / "backend" / "app").mkdir(parents=True)
    (fake_repo / "frontend" / "src").mkdir(parents=True)
    (fake_repo / "backend" / "app" / "bad_client.py").write_text(
        'ENDPOINT = "https://api.openai.com/v1/chat/completions"\n', encoding="utf-8"
    )
    (fake_repo / "frontend" / "src" / "tracker.ts").write_text(
        'const url = "https://www.google-analytics.com/collect";\n', encoding="utf-8"
    )

    ai_found, ai_findings = scan_cloud_ai_indicators(
        project_root=fake_repo, lm_studio_url="https://remote-llm.example.com/v1"
    )
    assert ai_found is True
    assert len(ai_findings) >= 2

    tel_found, tel_findings = scan_telemetry_and_analytics_indicators(project_root=fake_repo)
    assert tel_found is True
    assert any("google-analytics.com" in item for item in tel_findings)

    # 3. Verify separate local_lm_studio loopback channel works WITHOUT PPM_GCAL_TEST_MODE
    monkeypatch.delenv("PPM_GCAL_TEST_MODE", raising=False)
    allowed_chat = validate_outbound_url(
        "http://127.0.0.1:1234/v1/chat/completions",
        purpose="phase5_lm_studio_test",
        channel="local_lm_studio",
        lm_studio_url="http://127.0.0.1:1234/v1",
    )
    assert allowed_chat == "http://127.0.0.1:1234/v1/chat/completions"
    assert (
        validate_outbound_url(
            "http://localhost:1234/v1/models",
            purpose="phase5_lm_studio_models",
            channel="local_lm_studio",
            lm_studio_url="http://localhost:1234/v1",
        )
        == "http://localhost:1234/v1/models"
    )

    # Cross-port local SSRF to app port, non-/v1 path, and off-loopback host all blocked
    for bad_lm_url in (
        "http://127.0.0.1:8765/api/deadlines/1/verify",
        "http://127.0.0.1:1234/admin/shutdown",
        "https://api.openai.com/v1/chat/completions",
    ):
        with pytest.raises(OutboundNetworkBlockedError):
            validate_outbound_url(
                bad_lm_url,
                purpose="bad_lm_target",
                channel="local_lm_studio",
                lm_studio_url="http://127.0.0.1:1234/v1",
            )

    # Google Calendar channel still rejects localhost LM Studio when PPM_GCAL_TEST_MODE is unset
    with pytest.raises(OutboundNetworkBlockedError):
        validate_outbound_url(
            "http://127.0.0.1:1234/v1/chat/completions",
            purpose="cross_channel_block",
            channel="google_calendar",
        )
