from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import build_engine, get_engine, migrate_database_location, run_integrity_check
from app.core.migrations import run_migrations
from app.main import create_app
from app.models.portfolio import PatentApplication


def test_sqlite_pragmas_and_integrity(isolated_env):
    report = run_integrity_check(get_engine())
    assert report["ok"] is True
    assert report["integrity_check"] == ["ok"]
    assert report["foreign_key_violations"] == []
    assert report["foreign_keys"] == 1
    assert report["journal_mode"].lower() == "wal"
    # PRAGMA synchronous = FULL corresponds to integer 2 in SQLite
    assert report["synchronous"] == 2


def test_foreign_key_enforcement_rejects_orphan_application(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        orphan = PatentApplication(
            family_id=999999,
            jurisdiction_code="USPTO",
            application_type="provisional",
            status="drafting",
        )
        db.add(orphan)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_relocate_database_preserves_rows_and_integrity(isolated_env):
    old_db: Path = isolated_env["db_path"]
    new_db: Path = isolated_env["tmp_path"] / "relocated_ssd" / "patents_moved.db"

    with get_engine().connect() as conn:
        old_count = conn.execute(text("SELECT COUNT(*) FROM patent_applications")).scalar_one()

    result = migrate_database_location(str(new_db))
    assert Path(result["new_database_path"]).exists()
    assert old_db.exists()  # Safety fallback untouched
    assert result["integrity"]["ok"] is True
    assert str(get_engine().url.database) == str(new_db)

    with get_engine().connect() as conn:
        new_count = conn.execute(text("SELECT COUNT(*) FROM patent_applications")).scalar_one()
    assert new_count == old_count


def test_live_db_rejects_external_volume_path(isolated_env, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS", raising=False)
    with pytest.raises(RuntimeError, match="internal Mac SSD"):
        build_engine("/Volumes/ExternalSSD/forbidden_external.db")
    with pytest.raises(RuntimeError, match="internal Mac SSD"):
        migrate_database_location("/Volumes/ExternalSSD/forbidden_relocate.db")


def test_missing_or_mismatched_db_refuses_silent_creation(isolated_env):
    db_path: Path = isolated_env["db_path"]
    get_engine().dispose()

    # Move existing registered DB away -> must refuse silent empty replacement!
    parked = db_path.with_suffix(".parked.db")
    db_path.rename(parked)
    with pytest.raises(RuntimeError, match="Refusing to silently"):
        run_migrations()
    with pytest.raises(RuntimeError, match="Refusing to silently"):
        get_engine(force_reload=True)

    # Place a valid-schema but DIFFERENT empty DB -> must reject database_id mismatch!
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);")
    conn.execute("INSERT INTO app_settings (key, value, updated_at) VALUES ('database_id', 'wrong-db-uuid', '2026-01-01');")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="mismatch"):
        get_engine(force_reload=True)

    # Restore original DB cleanly
    db_path.unlink()
    parked.rename(db_path)
    get_engine(force_reload=True)


def test_loopback_only_middleware_blocks_lan_clients(isolated_env):
    app = create_app()
    lan_client = TestClient(app, base_url="http://127.0.0.1:8765", client=("192.168.1.50", 51234))
    resp = lan_client.get("/api/health")
    assert resp.status_code == 403
    assert "loopback" in resp.json()["detail"].lower()

    local_client = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))
    resp_ok = local_client.get("/api/health")
    assert resp_ok.status_code == 200


def test_host_header_and_cross_site_csrf_protection(isolated_env):
    app = create_app(app_port=8765)
    local_client = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))
    localhost_client = TestClient(app, base_url="http://localhost:8765", client=("127.0.0.1", 51234))

    # 1. Valid loopback Hosts on exact port succeed for GET
    assert local_client.get("/api/health").status_code == 200
    assert localhost_client.get("/api/health").status_code == 200

    # 2. DNS rebinding / wrong-port / missing-port Host headers must be rejected with 403
    for bad_host in ("evil.attacker.com:8765", "127.0.0.1:9999", "127.0.0.1", "localhost"):
        bad_get = local_client.get("/api/health", headers={"Host": bad_host})
        assert bad_get.status_code == 403, f"Expected 403 for Host={bad_host}, got {bad_get.status_code}"

    # 3. Create a provisional deadline via unit-test client to test bodiless CSRF protection on verify
    dls = isolated_env["client"].get("/api/deadlines", params={"verification_status": "provisional"}).json()
    prov_id = dls[0]["id"]

    verify_url = f"/api/deadlines/{prov_id}/verify"

    # Reject cross-site / null / mismatched Origin / missing-header POSTs without touching provisional state
    blocked_cases = [
        {"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
        {"Origin": "null", "Sec-Fetch-Site": "cross-site"},
        {"Origin": "https://evil.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "http://localhost:8765", "Sec-Fetch-Site": "same-site"},
        {},  # Bodiless real-TCP POST omitting Origin & Sec-Fetch-Site
    ]
    for hdrs in blocked_cases:
        res = local_client.post(verify_url, headers=hdrs)
        assert res.status_code == 403, f"Expected 403 for headers={hdrs}, got {res.status_code}"

    # Confirm the provisional deadline was NOT modified
    still_prov = next(d for d in local_client.get("/api/deadlines").json() if d["id"] == prov_id)
    assert still_prov["verification_status"] == "provisional"

    # 4. Valid same-origin POST succeeds cleanly
    ok_post = local_client.post(
        verify_url,
        headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"},
    )
    assert ok_post.status_code == 200
    assert ok_post.json()["verification_status"] == "verified"


def test_dev_origin_env_var_allows_vite_posts_only_when_configured(
    isolated_env, monkeypatch: pytest.MonkeyPatch
):
    apps = isolated_env["client"].get("/api/applications").json()
    app_id = apps[0]["id"]

    # 1. Without PPM_DEV_ORIGIN, Vite cross-port POST gets 403
    monkeypatch.delenv("PPM_DEV_ORIGIN", raising=False)
    app_no_dev = create_app(app_port=8765)
    client_no_dev = TestClient(app_no_dev, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))
    denied = client_no_dev.post(
        "/api/deadlines",
        headers={"Origin": "http://127.0.0.1:5173", "Sec-Fetch-Site": "same-site"},
        json={
            "application_id": app_id,
            "title": "Blocked without PPM_DEV_ORIGIN",
            "classification": "internal_reminder",
            "due_date": "2027-06-01",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert denied.status_code == 403

    # 2. With PPM_DEV_ORIGIN=http://127.0.0.1:5173, Vite POST succeeds while foreign origins stay blocked
    monkeypatch.setenv("PPM_DEV_ORIGIN", "http://127.0.0.1:5173")
    app_with_dev = create_app(app_port=8765)
    client_with_dev = TestClient(app_with_dev, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))
    allowed = client_with_dev.post(
        "/api/deadlines",
        headers={"Origin": "http://127.0.0.1:5173", "Sec-Fetch-Site": "same-site"},
        json={
            "application_id": app_id,
            "title": "Allowed via PPM_DEV_ORIGIN",
            "classification": "internal_reminder",
            "due_date": "2027-06-02",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert allowed.status_code == 201, allowed.text

    still_blocked_evil = client_with_dev.post(
        "/api/deadlines",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
        json={
            "application_id": app_id,
            "title": "Evil Origin",
            "classification": "internal_reminder",
            "due_date": "2027-06-03",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert still_blocked_evil.status_code == 403

    still_blocked_missing = client_with_dev.post(
        "/api/deadlines",
        json={
            "application_id": app_id,
            "title": "Missing Headers",
            "classification": "internal_reminder",
            "due_date": "2027-06-04",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert still_blocked_missing.status_code == 403

    # 3. Non-loopback PPM_DEV_ORIGIN is ignored and rejected
    monkeypatch.setenv("PPM_DEV_ORIGIN", "https://evil.example")
    app_bad_dev = create_app(app_port=8765)
    client_bad_dev = TestClient(app_bad_dev, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))
    blocked_non_loopback = client_bad_dev.post(
        "/api/deadlines",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
        json={
            "application_id": app_id,
            "title": "Non-loopback Dev Origin",
            "classification": "internal_reminder",
            "due_date": "2027-06-05",
            "source_type": "manual",
            "verification_status": "provisional",
        },
    )
    assert blocked_non_loopback.status_code == 403
