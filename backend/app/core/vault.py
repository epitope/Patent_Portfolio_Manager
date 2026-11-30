from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import is_volume_available, load_config, save_config

SENTINEL_FILENAME = ".patent_vault.json"
VAULT_SUBDIRS = [
    "families",
    "quotations",
    "invoices",
    "assignments_and_ownership",
]


def _get_setting(db: Session, key: str) -> str | None:
    from app.models.documents_system import AppSetting

    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    return row.value if row else None


def _set_setting(db: Session, key: str, value: str) -> None:
    from app.models.documents_system import AppSetting

    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=key, value=value))
    db.flush()


def _log_audit(db: Session, action: str, entity_type: str, entity_id: str | None, detail: dict[str, Any]) -> None:
    from app.models.documents_system import AuditLog

    db.add(
        AuditLog(
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail_json=json.dumps(detail),
        )
    )
    db.flush()


def _check_writable(directory: Path) -> bool:
    probe = directory / f".ppm_vault_write_test_{uuid.uuid4().hex}"
    try:
        probe.write_text("ok", encoding="utf-8")
        return True
    except OSError:
        return False
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass


def check_vault_health(vault_path_str: str | None = None, db: Session | None = None) -> dict[str, Any]:
    cfg = load_config()
    vpath = Path(vault_path_str or cfg.vault_path).expanduser()
    expected_vault_id = _get_setting(db, "expected_vault_id") if db is not None else None

    mounted, mount_reason = is_volume_available(vpath)
    if not mounted:
        return {
            "state": "offline_unmounted",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": None,
            "volume_mounted": False,
            "writable": False,
            "can_read_files": False,
            "can_write_files": False,
            "message": (
                f"Document Vault offline: {mount_reason} "
                "Portfolio records remain safe on your internal SSD; document operations are paused until the drive is reconnected."
            ),
        }

    if not vpath.exists():
        return {
            "state": "offline_missing_dir",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": None,
            "volume_mounted": True,
            "writable": False,
            "can_read_files": False,
            "can_write_files": False,
            "message": (
                f"Vault folder not found at {vpath}. "
                "No empty replacement folder was created so existing database references remain intact."
            ),
        }

    sentinel_path = vpath / SENTINEL_FILENAME
    writable = _check_writable(vpath)

    if not sentinel_path.exists():
        return {
            "state": "uninitialized",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": None,
            "volume_mounted": True,
            "writable": writable,
            "can_read_files": False,
            "can_write_files": False,
            "message": (
                f"Directory exists at {vpath} but has not been initialized as a Patent Vault "
                f"(missing {SENTINEL_FILENAME})."
            ),
        }

    try:
        sentinel_data = json.loads(sentinel_path.read_text(encoding="utf-8"))
        actual_vault_id = sentinel_data.get("vault_id")
    except Exception as exc:
        return {
            "state": "mismatch_sentinel",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": None,
            "volume_mounted": True,
            "writable": writable,
            "can_read_files": False,
            "can_write_files": False,
            "message": f"Vault sentinel file {SENTINEL_FILENAME} could not be read: {exc}",
        }

    if expected_vault_id and actual_vault_id != expected_vault_id:
        return {
            "state": "mismatch_sentinel",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": actual_vault_id,
            "volume_mounted": True,
            "writable": writable,
            "can_read_files": False,
            "can_write_files": False,
            "message": (
                f"Vault ID mismatch! Database expects '{expected_vault_id}', "
                f"but folder holds '{actual_vault_id}'. Operations blocked to protect document links."
            ),
        }

    if not writable:
        return {
            "state": "read_only",
            "vault_path": str(vpath),
            "expected_vault_id": expected_vault_id,
            "actual_vault_id": actual_vault_id,
            "volume_mounted": True,
            "writable": False,
            "can_read_files": True,
            "can_write_files": False,
            "message": f"Vault at {vpath} is mounted read-only. Reads allowed; writes blocked.",
        }

    return {
        "state": "online",
        "vault_path": str(vpath),
        "expected_vault_id": expected_vault_id or actual_vault_id,
        "actual_vault_id": actual_vault_id,
        "volume_mounted": True,
        "writable": True,
        "can_read_files": True,
        "can_write_files": True,
        "message": f"Document Vault online and verified at {vpath}.",
    }


def require_vault_online(db: Session, write: bool = True) -> dict[str, Any]:
    health = check_vault_health(db=db)
    if write and health["state"] != "online":
        raise HTTPException(
            status_code=503,
            detail={
                "error": "vault_unavailable",
                "vault_state": health["state"],
                "message": health["message"],
                "vault_path": health["vault_path"],
            },
        )
    if not write and health["state"] not in ("online", "read_only"):
        raise HTTPException(
            status_code=503,
            detail={
                "error": "vault_unavailable",
                "vault_state": health["state"],
                "message": health["message"],
                "vault_path": health["vault_path"],
            },
        )
    return health


def initialize_vault(vault_path_str: str, db: Session, force_new: bool = False) -> dict[str, Any]:
    vpath = Path(vault_path_str).expanduser()
    mounted, mount_reason = is_volume_available(vpath)
    if not mounted:
        raise HTTPException(status_code=503, detail=f"Cannot initialize vault: {mount_reason}")

    vpath.mkdir(parents=True, exist_ok=True)
    for sub in VAULT_SUBDIRS:
        (vpath / sub).mkdir(parents=True, exist_ok=True)

    sentinel_path = vpath / SENTINEL_FILENAME
    expected_vault_id = _get_setting(db, "expected_vault_id")

    if sentinel_path.exists() and not force_new:
        sentinel_data = json.loads(sentinel_path.read_text(encoding="utf-8"))
        actual_id = sentinel_data["vault_id"]
        if expected_vault_id and expected_vault_id != actual_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Existing vault sentinel '{actual_id}' does not match DB expected_vault_id "
                    f"'{expected_vault_id}'. Use relocate/initialize_new explicitly if intended."
                ),
            )
        _set_setting(db, "expected_vault_id", actual_id)
    else:
        new_id = str(uuid.uuid4())
        sentinel_data = {
            "vault_id": new_id,
            "app": "PatentPortfolioManager",
            "schema_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        tmp = sentinel_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(sentinel_data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, sentinel_path)
        _set_setting(db, "expected_vault_id", new_id)

    cfg = load_config()
    cfg.vault_path = str(vpath)
    save_config(cfg)

    _log_audit(
        db,
        action="vault_initialized",
        entity_type="vault",
        entity_id=_get_setting(db, "expected_vault_id"),
        detail={"vault_path": str(vpath), "force_new": force_new},
    )
    db.commit()
    return check_vault_health(str(vpath), db)


def relocate_vault(
    new_vault_path_str: str,
    mode: str,
    db: Session,
    confirm_reset_vault: bool = False,
) -> dict[str, Any]:
    """
    Reconfigure vault path independently of database path.
    - mode == 'reconnect': points to a moved/re-mounted existing vault whose sentinel vault_id matches expected_vault_id.
    - mode == 'initialize_new': initializes a fresh vault at new_vault_path_str. Blocked with 409 if an existing vault
      or indexed documents are already registered unless confirm_reset_vault=True.
    """
    from sqlalchemy import func
    from app.models.documents_system import Document

    new_path = Path(new_vault_path_str).expanduser()
    mounted, mount_reason = is_volume_available(new_path)
    if not mounted:
        raise HTTPException(status_code=503, detail=f"Target vault location unavailable: {mount_reason}")

    if mode == "reconnect":
        health = check_vault_health(str(new_path), db)
        if health["state"] not in ("online", "read_only"):
            raise HTTPException(
                status_code=400,
                detail=f"Cannot reconnect vault at {new_path}: {health['message']}",
            )
        cfg = load_config()
        old_path = cfg.vault_path
        cfg.vault_path = str(new_path)
        save_config(cfg)
        _log_audit(
            db,
            action="vault_reconnected",
            entity_type="vault",
            entity_id=health["actual_vault_id"],
            detail={"old_path": old_path, "new_path": str(new_path)},
        )
        db.commit()
        return check_vault_health(str(new_path), db)

    if mode == "initialize_new":
        expected_vault_id = _get_setting(db, "expected_vault_id")
        doc_count = db.execute(select(func.count(Document.id))).scalar_one()
        if (expected_vault_id is not None or doc_count > 0) and not confirm_reset_vault:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Existing vault (ID={expected_vault_id}) and {doc_count} indexed document record(s) are already registered. "
                    "Refusing to silently switch to an empty vault; reconnect the original vault instead."
                ),
            )
        return initialize_vault(str(new_path), db, force_new=True)

    raise HTTPException(status_code=400, detail=f"Unsupported relocate mode '{mode}'. Use 'reconnect' or 'initialize_new'.")
