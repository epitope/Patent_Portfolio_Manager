from __future__ import annotations

import concurrent.futures
import json
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.config import load_config, save_config
from app.core.vault import check_vault_health, require_vault_online
from app.models.documents_system import Document
from app.services.backup_service import create_verified_backup, verify_backup_archive


def test_vault_health_guard_and_offline_safety(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    tmp_path: Path = isolated_env["tmp_path"]

    with SessionFactory() as db:
        initial_doc_count = db.execute(select(func.count(Document.id))).scalar_one()
        assert initial_doc_count == 3

        # 1. Online check
        online = check_vault_health(db=db)
        assert online["state"] == "online"
        assert online["can_write_files"] is True

        # 2. Unmounted external volume detection (must NEVER create stub directory!)
        unmounted_path = Path("/Volumes/NONEXISTENT_EXTERNAL_SSD_TEST/Vault")
        unmounted = check_vault_health(str(unmounted_path), db=db)
        assert unmounted["state"] == "offline_unmounted"
        assert unmounted["volume_mounted"] is False
        assert unmounted["can_write_files"] is False
        assert not unmounted_path.exists()

        # 3. Point active config to unmounted path and verify require_vault_online raises 503
        cfg = load_config()
        orig_vault = cfg.vault_path
        cfg.vault_path = str(unmounted_path)
        save_config(cfg)

        with pytest.raises(HTTPException) as exc_info:
            require_vault_online(db, write=True)
        assert exc_info.value.status_code == 503

        # 4. Missing dir check
        missing_dir = tmp_path / "missing_vault_folder"
        missing_health = check_vault_health(str(missing_dir), db=db)
        assert missing_health["state"] == "offline_missing_dir"
        assert not missing_dir.exists()

        # 5. Mismatched sentinel ID check
        wrong_vault = tmp_path / "wrong_vault"
        wrong_vault.mkdir()
        (wrong_vault / ".patent_vault.json").write_text(
            json.dumps({"vault_id": "00000000-0000-0000-0000-000000000000"}),
            encoding="utf-8",
        )
        mismatch = check_vault_health(str(wrong_vault), db=db)
        assert mismatch["state"] == "mismatch_sentinel"

        # Restore original config and confirm ZERO DB document records were lost
        cfg.vault_path = orig_vault
        save_config(cfg)
        after_doc_count = db.execute(select(func.count(Document.id))).scalar_one()
        assert after_doc_count == initial_doc_count


def test_sha256_verified_backup_secondary_copy_and_tamper_detection(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    backup_dir: Path = isolated_env["backup_dir"]
    secondary_dir: Path = isolated_env["tmp_path"] / "second_device_backups"

    with SessionFactory() as db:
        res = create_verified_backup(
            db=db,
            target_dir_str=str(backup_dir),
            include_vault=True,
            secondary_copy_dir_str=str(secondary_dir),
            notes="Automated pytest verification backup",
        )
        assert res["verification_status"] == "verified"
        assert res["vault_included"] is True
        assert res["file_count"] >= 5  # DB + sentinel + 3 sample PDFs
        assert res["secondary_verified"] is True

        primary_zip = Path(res["archive_path"])
        secondary_zip = Path(res["secondary_copy_path"])
        assert primary_zip.exists()
        assert Path(str(primary_zip) + ".sha256").exists()
        assert secondary_zip.exists()

        # Independent archive verification passes
        rep = verify_backup_archive(str(primary_zip))
        assert rep["valid"] is True
        assert rep["db_integrity"] == ["ok"]

        # Tamper test 1: Flip 1 byte in copied archive -> sidecar & zip check detect corruption
        tampered_zip = isolated_env["tmp_path"] / "tampered_outer.zip"
        tampered_zip.write_bytes(primary_zip.read_bytes())
        Path(str(tampered_zip) + ".sha256").write_text(
            Path(str(primary_zip) + ".sha256").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        raw = bytearray(tampered_zip.read_bytes())
        raw[len(raw) // 2] ^= 0xFF
        tampered_zip.write_bytes(bytes(raw))

        tamper_rep_1 = verify_backup_archive(str(tampered_zip))
        assert tamper_rep_1["valid"] is False
        assert tamper_rep_1["sidecar_match"] is False

        # Tamper test 2: Replace a vault PDF inside the zip without updating manifest.json -> manifest SHA-256 catches it
        tampered_inner = isolated_env["tmp_path"] / "tampered_inner.zip"
        with zipfile.ZipFile(primary_zip, "r") as zin, zipfile.ZipFile(tampered_inner, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.endswith(".pdf"):
                    data = b"%PDF-TAMPERED-CONTENT"
                zout.writestr(item, data)

        tamper_rep_2 = verify_backup_archive(str(tampered_inner))
        assert tamper_rep_2["valid"] is False
        assert any(m["issue"] == "checksum_or_size_mismatch" for m in tamper_rep_2["mismatches"])


def test_controlled_external_drive_disconnect_and_reconnect(isolated_env, monkeypatch: pytest.MonkeyPatch):
    client = isolated_env["client"]
    vault_path: Path = isolated_env["vault_path"]
    SessionFactory = isolated_env["SessionFactory"]

    # Baseline online check
    h1 = client.get("/api/health").json()
    assert h1["vault"]["state"] == "online"
    orig_vault_id = h1["vault"]["actual_vault_id"]
    assert orig_vault_id

    # Simulate external drive physically unplugged
    import app.core.vault as vault_mod
    with monkeypatch.context() as mp:
        mp.setattr(
            vault_mod,
            "is_volume_available",
            lambda _p: (False, "Simulated external drive unplugged"),
        )

        h_off = client.get("/api/health").json()
        assert h_off["vault"]["state"] == "offline_unmounted"
        assert h_off["vault"]["can_write_files"] is False

        # Core portfolio reads continue working normally while offline
        assert client.get("/api/families").status_code == 200
        assert len(client.get("/api/families").json()) == 3

        # Full backup requiring vault must safely return 503
        bk_off = client.post("/api/system/backups", json={"include_vault": True})
        assert bk_off.status_code == 503

    # Reconnect volume and verify state returns to online with intact vault ID & zero lost docs
    h_reconnected = client.post("/api/system/storage/vault/check").json()
    assert h_reconnected["state"] == "online"
    assert h_reconnected["actual_vault_id"] == orig_vault_id

    # Refusing silent switch to a new empty vault when documents already exist
    new_empty = isolated_env["tmp_path"] / "accidental_empty_vault"
    reset_resp = client.post(
        "/api/system/storage/vault/configure",
        json={"new_vault_path": str(new_empty), "mode": "initialize_new"},
    )
    assert reset_resp.status_code == 409

    with SessionFactory() as db:
        assert db.execute(select(func.count(Document.id))).scalar_one() == 3
    assert (vault_path / ".patent_vault.json").exists()


def test_concurrent_vault_health_checks_do_not_false_readonly(isolated_env):
    vault_path = str(isolated_env["vault_path"])

    def _probe(_idx: int) -> dict:
        return check_vault_health(vault_path_str=vault_path)

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(_probe, range(32)))

    assert all(r["state"] == "online" and r["writable"] is True for r in results)


def test_env_var_default_data_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Ensure storage defaults resolve via PPM_DATA_ROOT / explicit overrides or neutral home dir."""
    for var in ("PPM_DATA_ROOT", "PPM_VAULT_PATH", "PPM_BACKUP_DIR", "PPM_DB_PATH", "PPM_SNAPSHOTS_DIR"):
        monkeypatch.delenv(var, raising=False)

    # 1. Neutral home-directory defaults when no env vars are set
    cfg_neutral_path = tmp_path / "cfg_neutral" / "config.json"
    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_neutral_path))
    cfg_neutral = load_config()
    expected_home_root = Path.home() / "PatentPortfolioManager"
    assert cfg_neutral.vault_path == str(expected_home_root / "Patent_Vault")
    assert cfg_neutral.backup_dir == str(expected_home_root / "Patent_Backups")

    # 2. PPM_DATA_ROOT derives Patent_Vault and Patent_Backups underneath it
    ext_root = tmp_path / "ext_drive"
    monkeypatch.setenv("PPM_DATA_ROOT", str(ext_root))
    cfg_root_path = tmp_path / "cfg_root" / "config.json"
    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_root_path))
    cfg_root = load_config()
    assert cfg_root.vault_path == str(ext_root / "Patent_Vault")
    assert cfg_root.backup_dir == str(ext_root / "Patent_Backups")

    # 3. Explicit PPM_VAULT_PATH and PPM_BACKUP_DIR override PPM_DATA_ROOT
    custom_vault = tmp_path / "custom_vault"
    custom_backup = tmp_path / "custom_backups"
    monkeypatch.setenv("PPM_VAULT_PATH", str(custom_vault))
    monkeypatch.setenv("PPM_BACKUP_DIR", str(custom_backup))
    cfg_explicit_path = tmp_path / "cfg_explicit" / "config.json"
    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_explicit_path))
    cfg_explicit = load_config()
    assert cfg_explicit.vault_path == str(custom_vault)
    assert cfg_explicit.backup_dir == str(custom_backup)
