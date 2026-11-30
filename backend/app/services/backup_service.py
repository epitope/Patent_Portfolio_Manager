from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import is_volume_available, load_config
from app.core.database import create_db_snapshot, sha256_file
from app.core.vault import check_vault_health

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DB_ARCHIVE_PATH = "database/patents.db"


def _paths_overlap(a: Path, b: Path) -> bool:
    ar = a.resolve(strict=False)
    br = b.resolve(strict=False)
    return ar == br or ar.is_relative_to(br) or br.is_relative_to(ar)


def _volume_label_and_dev(path_str: str) -> tuple[str, bool, int | None]:
    p = Path(path_str).expanduser()
    mounted, _ = is_volume_available(p)
    parts = p.parts
    if len(parts) >= 3 and parts[0] == "/" and parts[1] == "Volumes":
        vol_root = Path("/Volumes") / parts[2]
        if vol_root.is_symlink() and vol_root.resolve() == Path("/"):
            label = "Internal SSD"
        else:
            label = f"/Volumes/{parts[2]}"
    else:
        label = "Internal SSD"

    st_dev: int | None = None
    if mounted:
        probe = p
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if probe.exists():
            st_dev = probe.stat().st_dev
    return label, mounted, st_dev


def get_backup_storage_topology(db: Session) -> dict[str, Any]:
    """
    Inspect single-SSD vs multi-device topology and recent verified backup retention
    without requiring a second physical drive for normal operation.
    """
    from app.models.documents_system import BackupHistory

    cfg = load_config()
    vault_vol, vault_mounted, vault_dev = _volume_label_and_dev(cfg.vault_path)
    backup_vol, backup_mounted, backup_dev = _volume_label_and_dev(cfg.backup_dir)
    proj_vol, _, proj_dev = _volume_label_and_dev(str(PROJECT_ROOT))
    db_vol, _, _ = _volume_label_and_dev(cfg.database_path)

    same_vol_vault = (
        (backup_dev is not None and vault_dev is not None and backup_dev == vault_dev)
        or backup_vol == vault_vol
    )
    same_vol_project = (
        (backup_dev is not None and proj_dev is not None and backup_dev == proj_dev)
        or backup_vol == proj_vol
    )

    verified_rows = (
        db.execute(
            db.query(BackupHistory)  # unused placeholder replaced below
        )
        if False
        else None
    )
    del verified_rows
    from sqlalchemy import select

    rows = (
        db.execute(
            select(BackupHistory)
            .where(BackupHistory.verification_status == "verified")
            .order_by(BackupHistory.created_at.desc(), BackupHistory.id.desc())
        )
        .scalars()
        .all()
    )

    existing_verified_rows = [
        r for r in rows if Path(r.archive_path).expanduser().exists()
    ]
    backup_dir_path = Path(cfg.backup_dir).expanduser()
    archives_on_disk = (
        sorted(backup_dir_path.glob("Patent_Backup_*.zip"))
        if backup_mounted and backup_dir_path.exists()
        else []
    )
    recent_verified_count = max(len(existing_verified_rows), len(rows) if not backup_mounted else len(existing_verified_rows))

    has_secondary_verified = any(
        bool(r.secondary_verified and r.secondary_copy_path and Path(r.secondary_copy_path).expanduser().exists())
        and _volume_label_and_dev(r.secondary_copy_path)[0] != backup_vol
        for r in rows
    )

    same_physical_ssd = same_vol_vault or same_vol_project
    protected_against_drive_failure = (not same_physical_ssd) or has_secondary_verified
    recommended_min = 3
    retention_healthy = recent_verified_count >= recommended_min

    if same_physical_ssd and not has_secondary_verified:
        single_drive_warning = (
            f"Backups in '{cfg.backup_dir}' are stored on the same physical SSD ({backup_vol}) as your "
            f"Document Vault and project files. They protect against accidental edits, deletion, or database corruption, "
            f"but do NOT protect against physical SSD hardware failure or loss. A second drive is optional for daily use; "
            f"you can copy backups to another drive anytime."
        )
    else:
        single_drive_warning = None

    return {
        "database_volume": db_vol,
        "vault_volume": vault_vol,
        "backup_volume": backup_vol,
        "project_volume": proj_vol,
        "backup_dedicated_folder_separate": (
            not _paths_overlap(Path(cfg.backup_dir).expanduser(), Path(cfg.vault_path).expanduser())
            and not _paths_overlap(Path(cfg.backup_dir).expanduser(), PROJECT_ROOT)
        ),
        "same_physical_volume_as_vault": same_vol_vault,
        "same_physical_volume_as_project": same_vol_project,
        "secondary_off_drive_copy_present": has_secondary_verified,
        "protected_against_physical_drive_failure": protected_against_drive_failure,
        "single_drive_warning": single_drive_warning,
        "recent_verified_backup_count": recent_verified_count,
        "archives_on_disk_count": len(archives_on_disk),
        "recommended_min_backups": recommended_min,
        "retention_healthy": retention_healthy,
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_backup_archive(archive_path_str: str) -> dict[str, Any]:
    """
    Independently verify a backup archive:
    1. Validate outer .sha256 sidecar if present.
    2. Verify zip structural integrity.
    3. Verify manifest.json exists and every file matches its recorded SHA-256 & byte size.
    4. Run SQLite PRAGMA integrity_check on the backed-up database inside the archive.
    """
    archive_path = Path(archive_path_str).expanduser()
    mounted, reason = is_volume_available(archive_path)
    if not mounted:
        raise HTTPException(status_code=503, detail=f"Backup location unavailable: {reason}")
    if not archive_path.exists():
        raise HTTPException(status_code=404, detail=f"Backup archive not found at {archive_path}")

    actual_archive_sha256 = sha256_file(archive_path)
    sidecar_path = Path(str(archive_path) + ".sha256")
    sidecar_checked = False
    sidecar_match = True
    mismatches: list[dict[str, Any]] = []

    if sidecar_path.exists():
        sidecar_checked = True
        expected_hex = sidecar_path.read_text(encoding="utf-8").strip().split()[0].lower()
        if expected_hex != actual_archive_sha256.lower():
            sidecar_match = False
            mismatches.append(
                {
                    "archive_path": archive_path.name + ".sha256",
                    "issue": "archive_sha256_mismatch",
                    "expected": expected_hex,
                    "actual": actual_archive_sha256,
                }
            )

    checked_files = 0
    db_integrity: list[str] = []
    db_ok = False
    manifest: dict[str, Any] = {}

    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                mismatches.append({"archive_path": bad_member, "issue": "zip_crc_error"})

            if "manifest.json" not in zf.namelist():
                mismatches.append({"archive_path": "manifest.json", "issue": "missing_manifest"})
                return {
                    "valid": False,
                    "archive_path": str(archive_path),
                    "archive_sha256": actual_archive_sha256,
                    "sidecar_checked": sidecar_checked,
                    "sidecar_match": sidecar_match,
                    "checked_files": 0,
                    "db_integrity": [],
                    "mismatches": mismatches,
                }

            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            manifest_files = manifest.get("files", [])

            for entry in manifest_files:
                arc_name = entry["archive_path"]
                if arc_name not in zf.namelist():
                    mismatches.append({"archive_path": arc_name, "issue": "missing_file"})
                    continue
                h = hashlib.sha256()
                total_size = 0
                with zf.open(arc_name, "r") as member:
                    for chunk in iter(lambda: member.read(1024 * 1024), b""):
                        h.update(chunk)
                        total_size += len(chunk)
                checked_files += 1
                actual_hash = h.hexdigest()
                if actual_hash != entry["sha256"] or total_size != entry["size_bytes"]:
                    mismatches.append(
                        {
                            "archive_path": arc_name,
                            "issue": "checksum_or_size_mismatch",
                            "expected_sha256": entry["sha256"],
                            "actual_sha256": actual_hash,
                            "expected_size": entry["size_bytes"],
                            "actual_size": total_size,
                        }
                    )

            # Extract DB temporarily next to archive (avoids internal SSD usage) and verify SQLite integrity
            if DB_ARCHIVE_PATH in zf.namelist():
                temp_parent = archive_path.parent if os.access(archive_path.parent, os.W_OK) else None
                with tempfile.TemporaryDirectory(dir=temp_parent, prefix=".verify_") as tmpdir:
                    tmp_db = Path(tmpdir) / "verify.db"
                    with zf.open(DB_ARCHIVE_PATH, "r") as src, tmp_db.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    conn = sqlite3.connect(str(tmp_db), timeout=10)
                    try:
                        cur = conn.cursor()
                        db_integrity = [r[0] for r in cur.execute("PRAGMA integrity_check;").fetchall()]
                        fk_errs = cur.execute("PRAGMA foreign_key_check;").fetchall()
                        cur.close()
                        db_ok = db_integrity == ["ok"] and len(fk_errs) == 0
                        if not db_ok:
                            mismatches.append(
                                {
                                    "archive_path": DB_ARCHIVE_PATH,
                                    "issue": "sqlite_integrity_failed",
                                    "integrity": db_integrity,
                                    "fk_errors": len(fk_errs),
                                }
                            )
                    finally:
                        conn.close()
            else:
                mismatches.append({"archive_path": DB_ARCHIVE_PATH, "issue": "missing_database"})
    except zipfile.BadZipFile as exc:
        mismatches.append({"archive_path": archive_path.name, "issue": f"bad_zip: {exc}"})

    return {
        "valid": len(mismatches) == 0 and db_ok and sidecar_match,
        "archive_path": str(archive_path),
        "archive_sha256": actual_archive_sha256,
        "sidecar_checked": sidecar_checked,
        "sidecar_match": sidecar_match,
        "checked_files": checked_files,
        "vault_included": manifest.get("vault_included", False),
        "db_integrity": db_integrity,
        "mismatches": mismatches,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


def create_verified_backup(
    db: Session,
    target_dir_str: str | None = None,
    include_vault: bool = True,
    secondary_copy_dir_str: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """
    Create a SHA-256 verified backup archive on external storage (with optional
    verified copy to a secondary storage device). Uses SQLite's online backup API
    and stages temporary files inside target_dir to avoid consuming internal SSD space.
    """
    from app.models.documents_system import AuditLog, BackupHistory

    cfg = load_config()
    target_dir = Path(target_dir_str or cfg.backup_dir).expanduser()

    mounted, reason = is_volume_available(target_dir)
    if not mounted:
        raise HTTPException(status_code=503, detail=f"Backup destination unavailable: {reason}")

    vault_dir = Path(cfg.vault_path).expanduser()
    if _paths_overlap(target_dir, vault_dir) or _paths_overlap(target_dir, PROJECT_ROOT):
        raise HTTPException(
            status_code=400,
            detail=(
                "Backup archives must be stored in a dedicated folder separate from the live "
                "Document Vault and the project source folder."
            ),
        )

    secondary_dir: Path | None = None
    if secondary_copy_dir_str and secondary_copy_dir_str.strip():
        secondary_dir = Path(secondary_copy_dir_str.strip()).expanduser()
        sec_mounted, sec_reason = is_volume_available(secondary_dir)
        if not sec_mounted:
            raise HTTPException(status_code=503, detail=f"Secondary copy destination unavailable: {sec_reason}")

    vault_health = check_vault_health(db=db)
    if include_vault and vault_health["state"] not in ("online", "read_only"):
        raise HTTPException(
            status_code=503,
            detail=(
                f"Cannot create full backup while Document Vault is {vault_health['state']}: "
                f"{vault_health['message']} Reconnect the vault or run a DB-only backup."
            ),
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_name = f"Patent_Backup_{ts}.zip"
    archive_path = target_dir / archive_name
    if archive_path.exists():
        archive_name = f"Patent_Backup_{ts}_{uuid.uuid4().hex[:6]}.zip"
        archive_path = target_dir / archive_name

    stage_dir = target_dir / f".tmp_backup_{ts}_{uuid.uuid4().hex[:6]}"
    stage_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip_path = stage_dir / (archive_name + ".tmp")

    manifest_files: list[dict[str, Any]] = []
    db_snap_info: dict[str, Any] = {}

    try:
        # 1. Online SQLite DB snapshot into external staging folder
        snap_db_path = stage_dir / "patents.db"
        db_snap_info = create_db_snapshot(cfg.database_path, snap_db_path)

        with zipfile.ZipFile(tmp_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            # Add database
            zf.write(snap_db_path, arcname="database/patents.db")
            manifest_files.append(
                {
                    "archive_path": "database/patents.db",
                    "size_bytes": db_snap_info["size_bytes"],
                    "sha256": db_snap_info["sha256"],
                }
            )

            # Add Document Vault files if requested
            if include_vault:
                vault_root = Path(cfg.vault_path).expanduser()
                for root, _dirs, files in os.walk(vault_root):
                    for fname in sorted(files):
                        if fname == ".DS_Store" or fname.endswith(".tmp"):
                            continue
                        full_file = Path(root) / fname
                        rel_path = full_file.relative_to(vault_root).as_posix()
                        arc_name = f"vault/{rel_path}"
                        file_sha = sha256_file(full_file)
                        file_size = full_file.stat().st_size
                        zf.write(full_file, arcname=arc_name)
                        manifest_files.append(
                            {
                                "archive_path": arc_name,
                                "size_bytes": file_size,
                                "sha256": file_sha,
                            }
                        )

            manifest = {
                "backup_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "base_currency": cfg.base_currency,
                "database_source_path": cfg.database_path,
                "vault_source_path": cfg.vault_path if include_vault else None,
                "vault_id": vault_health.get("actual_vault_id"),
                "vault_included": include_vault,
                "db_sha256": db_snap_info["sha256"],
                "file_count": len(manifest_files),
                "files": manifest_files,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")

        # Finalize archive + .sha256 sidecar atomically
        os.replace(tmp_zip_path, archive_path)
        archive_sha256 = sha256_file(archive_path)
        sidecar_path = Path(str(archive_path) + ".sha256")
        tmp_sidecar = sidecar_path.with_suffix(".sha256.tmp")
        tmp_sidecar.write_text(f"{archive_sha256}  {archive_path.name}\n", encoding="utf-8")
        os.replace(tmp_sidecar, sidecar_path)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    # 2. Immediately verify the written archive & every file inside it
    verification = verify_backup_archive(str(archive_path))
    if not verification["valid"]:
        raise HTTPException(
            status_code=500,
            detail=f"Backup was written but failed post-write SHA-256 verification: {verification['mismatches']}",
        )

    # 3. Optional verified copy to secondary device
    secondary_archive_path: str | None = None
    secondary_verified = False
    if secondary_dir is not None:
        secondary_dir.mkdir(parents=True, exist_ok=True)
        sec_zip = secondary_dir / archive_path.name
        sec_tmp = secondary_dir / (archive_path.name + ".tmp")
        shutil.copy2(archive_path, sec_tmp)
        os.replace(sec_tmp, sec_zip)

        sec_sidecar = Path(str(sec_zip) + ".sha256")
        sec_sidecar_tmp = sec_sidecar.with_suffix(".sha256.tmp")
        shutil.copy2(sidecar_path, sec_sidecar_tmp)
        os.replace(sec_sidecar_tmp, sec_sidecar)

        sec_sha = sha256_file(sec_zip)
        if sec_sha != archive_sha256:
            raise HTTPException(
                status_code=500,
                detail=f"Secondary backup copy checksum mismatch! Primary={archive_sha256}, Secondary={sec_sha}",
            )
        secondary_archive_path = str(sec_zip)
        secondary_verified = True

    # 4. Record in backup_history & audit_log
    archive_size = archive_path.stat().st_size
    record = BackupHistory(
        archive_path=str(archive_path),
        archive_sha256=archive_sha256,
        db_sha256=db_snap_info["sha256"],
        vault_included=include_vault,
        file_count=len(manifest_files),
        size_bytes=archive_size,
        verification_status="verified",
        secondary_copy_path=secondary_archive_path,
        secondary_verified=secondary_verified,
        notes=notes,
    )
    db.add(record)
    db.add(
        AuditLog(
            action="backup_created_and_verified",
            entity_type="backup",
            entity_id=archive_name,
            detail_json=json.dumps(
                {
                    "archive_path": str(archive_path),
                    "archive_sha256": archive_sha256,
                    "file_count": len(manifest_files),
                    "secondary_copy_path": secondary_archive_path,
                }
            ),
        )
    )
    db.commit()
    db.refresh(record)

    return {
        "id": record.id,
        "archive_path": record.archive_path,
        "sidecar_path": str(sidecar_path),
        "archive_sha256": record.archive_sha256,
        "db_sha256": record.db_sha256,
        "vault_included": record.vault_included,
        "file_count": record.file_count,
        "size_bytes": record.size_bytes,
        "verification_status": record.verification_status,
        "secondary_copy_path": record.secondary_copy_path,
        "secondary_verified": record.secondary_verified,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "verification_report": verification,
    }


def test_restore_backup_archive(
    db: Session,
    archive_path_str: str,
    restore_dir_str: str | None = None,
    keep_restored_files: bool = False,
) -> dict[str, Any]:
    """
    Perform a safe isolated test restoration of a verified backup archive without
    modifying or overwriting the live SQLite database, Document Vault, or project files.
    """
    from app.models.documents_system import AuditLog

    cfg = load_config()
    archive_path = Path(archive_path_str).expanduser()
    live_db_path = Path(cfg.database_path).expanduser()
    live_vault_path = Path(cfg.vault_path).expanduser()

    explicit_restore_dir = Path(restore_dir_str.strip()).expanduser() if (restore_dir_str and restore_dir_str.strip()) else None
    if explicit_restore_dir is not None:
        sec_mounted, sec_reason = is_volume_available(explicit_restore_dir)
        if not sec_mounted:
            raise HTTPException(status_code=503, detail=f"Test restore destination unavailable: {sec_reason}")
        if (
            _paths_overlap(explicit_restore_dir, live_db_path.parent)
            or _paths_overlap(explicit_restore_dir, live_vault_path)
            or _paths_overlap(explicit_restore_dir, PROJECT_ROOT)
        ):
            raise HTTPException(
                status_code=400,
                detail="Isolated test-restore path must NOT overlap live database, Document Vault, or project directory.",
            )

    live_db_sha_before = sha256_file(live_db_path) if live_db_path.exists() else None
    verification = verify_backup_archive(str(archive_path))
    if not verification["valid"]:
        raise HTTPException(
            status_code=400,
            detail=f"Backup archive failed verification before test restore: {verification['mismatches']}",
        )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    if explicit_restore_dir is not None:
        restore_target = explicit_restore_dir
        restore_target.mkdir(parents=True, exist_ok=True)
        cleanup_after = not keep_restored_files
    else:
        parent_dir = archive_path.parent if os.access(archive_path.parent, os.W_OK) else Path(cfg.snapshots_dir).expanduser()
        restore_target = parent_dir / f".restore_test_{ts}_{uuid.uuid4().hex[:6]}"
        restore_target.mkdir(parents=True, exist_ok=True)
        cleanup_after = True

    restored_files_checked = 0
    restored_vault_docs_verified = 0
    restored_table_counts: dict[str, int] = {}
    restored_db_integrity: list[str] = []
    restored_fk_errors = 0
    mismatches: list[dict[str, Any]] = []
    vault_included = False

    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(restore_target)

        manifest = json.loads((restore_target / "manifest.json").read_text(encoding="utf-8"))
        vault_included = bool(manifest.get("vault_included", False))

        for entry in manifest.get("files", []):
            extracted = restore_target / entry["archive_path"]
            if not extracted.exists():
                mismatches.append({"archive_path": entry["archive_path"], "issue": "missing_after_extract"})
                continue
            actual_sha = sha256_file(extracted)
            actual_size = extracted.stat().st_size
            restored_files_checked += 1
            if actual_sha != entry["sha256"] or actual_size != entry["size_bytes"]:
                mismatches.append(
                    {
                        "archive_path": entry["archive_path"],
                        "issue": "checksum_or_size_mismatch_after_extract",
                        "expected": entry["sha256"],
                        "actual": actual_sha,
                    }
                )

        restored_db_path = restore_target / DB_ARCHIVE_PATH
        if not restored_db_path.exists():
            mismatches.append({"archive_path": DB_ARCHIVE_PATH, "issue": "missing_restored_db"})
        else:
            conn = sqlite3.connect(f"file:{restored_db_path}?mode=ro", uri=True, timeout=10)
            try:
                cur = conn.cursor()
                restored_db_integrity = [r[0] for r in cur.execute("PRAGMA integrity_check;").fetchall()]
                fk_rows = cur.execute("PRAGMA foreign_key_check;").fetchall()
                restored_fk_errors = len(fk_rows)
                for tbl in ("patent_families", "patent_applications", "deadlines", "documents"):
                    restored_table_counts[tbl] = cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                if vault_included:
                    doc_rows = cur.execute(
                        "SELECT id, vault_relative_path, sha256_hash FROM documents"
                    ).fetchall()
                    for doc_id, rel_path, expected_doc_sha in doc_rows:
                        restored_doc = restore_target / "vault" / rel_path
                        if not restored_doc.exists():
                            mismatches.append(
                                {
                                    "document_id": doc_id,
                                    "vault_relative_path": rel_path,
                                    "issue": "missing_restored_vault_document",
                                }
                            )
                            continue
                        if sha256_file(restored_doc).lower() != str(expected_doc_sha).lower():
                            mismatches.append(
                                {
                                    "document_id": doc_id,
                                    "vault_relative_path": rel_path,
                                    "issue": "restored_vault_document_sha256_mismatch",
                                }
                            )
                            continue
                        restored_vault_docs_verified += 1
                cur.close()
            finally:
                conn.close()

        live_db_sha_after = sha256_file(live_db_path) if live_db_path.exists() else None
        live_db_untouched = live_db_sha_before == live_db_sha_after

        valid = (
            len(mismatches) == 0
            and restored_db_integrity == ["ok"]
            and restored_fk_errors == 0
            and live_db_untouched
        )
    finally:
        if cleanup_after:
            shutil.rmtree(restore_target, ignore_errors=True)

    db.add(
        AuditLog(
            action="backup_test_restore_verified" if valid else "backup_test_restore_failed",
            entity_type="backup",
            entity_id=archive_path.name,
            detail_json=json.dumps(
                {
                    "archive_path": str(archive_path),
                    "valid": valid,
                    "restored_files_checked": restored_files_checked,
                    "restored_vault_docs_verified": restored_vault_docs_verified,
                    "restored_table_counts": restored_table_counts,
                    "live_db_untouched": live_db_untouched,
                }
            ),
        )
    )
    db.commit()

    return {
        "valid": valid,
        "archive_path": str(archive_path),
        "archive_sha256": verification["archive_sha256"],
        "isolated_restore_path": None if cleanup_after else str(restore_target),
        "cleaned_up_temp_dir": cleanup_after,
        "vault_included": vault_included,
        "restored_files_checked": restored_files_checked,
        "restored_vault_docs_verified": restored_vault_docs_verified,
        "restored_db_integrity": restored_db_integrity,
        "restored_fk_errors": restored_fk_errors,
        "restored_table_counts": restored_table_counts,
        "live_db_untouched": live_db_untouched,
        "mismatches": mismatches,
        "tested_at": datetime.now(timezone.utc).isoformat(),
    }
