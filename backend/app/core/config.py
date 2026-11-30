from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

APP_NAME = "PatentPortfolioManager"
DEFAULT_APP_SUPPORT_DIR = Path.home() / "Library" / "Application Support" / APP_NAME
DEFAULT_CONFIG_PATH = DEFAULT_APP_SUPPORT_DIR / "config.json"
DEFAULT_DB_PATH = DEFAULT_APP_SUPPORT_DIR / "db" / "patents.db"
DEFAULT_SNAPSHOTS_DIR = DEFAULT_APP_SUPPORT_DIR / "snapshots"
DEFAULT_DATA_ROOT = Path.home() / APP_NAME
DEFAULT_VAULT_PATH = DEFAULT_DATA_ROOT / "Patent_Vault"
DEFAULT_BACKUP_DIR = DEFAULT_DATA_ROOT / "Patent_Backups"


def get_default_data_root() -> Path:
    env_root = os.environ.get("PPM_DATA_ROOT", "").strip()
    return Path(env_root).expanduser() if env_root else DEFAULT_DATA_ROOT


def get_default_vault_path() -> Path:
    env_vault = os.environ.get("PPM_VAULT_PATH", "").strip()
    if env_vault:
        return Path(env_vault).expanduser()
    return get_default_data_root() / "Patent_Vault"


def get_default_backup_dir() -> Path:
    env_backup = os.environ.get("PPM_BACKUP_DIR", "").strip()
    if env_backup:
        return Path(env_backup).expanduser()
    return get_default_data_root() / "Patent_Backups"


class AppConfig(BaseModel):
    config_version: int = 1
    database_path: str = Field(default_factory=lambda: str(DEFAULT_DB_PATH))
    expected_database_id: Optional[str] = None
    snapshots_dir: str = Field(default_factory=lambda: str(DEFAULT_SNAPSHOTS_DIR))
    vault_path: str = Field(default_factory=lambda: str(get_default_vault_path()))
    backup_dir: str = Field(default_factory=lambda: str(get_default_backup_dir()))
    base_currency: str = "USD"
    lm_studio_url: str = "http://127.0.0.1:1234/v1"
    ai_enabled: bool = True
    ai_selected_model: Optional[str] = None
    ai_timeout_seconds: float = 60.0


def get_config_path() -> Path:
    env_path = os.environ.get("PPM_CONFIG_PATH")
    return Path(env_path).expanduser() if env_path else DEFAULT_CONFIG_PATH


def is_external_volume_path(path: Path | str) -> bool:
    """Return True if path resides under an external macOS /Volumes/<Name> mount."""
    p = Path(path).expanduser()
    resolved = p.resolve(strict=False)
    for candidate in (p, resolved):
        parts = candidate.parts
        if len(parts) >= 3 and parts[0] == "/" and parts[1] == "Volumes":
            vol_root = Path("/Volumes") / parts[2]
            if vol_root.is_symlink() and vol_root.resolve() == Path("/"):
                continue
            return True
    return False


def ensure_internal_ssd_db_path(path: Path | str) -> None:
    """Enforce that the live SQLite database stays on the internal Mac SSD."""
    if os.environ.get("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS") == "1":
        return
    if is_external_volume_path(path):
        raise RuntimeError(
            f"Live SQLite database must reside on the internal Mac SSD, not an external volume ({path})."
        )


def is_volume_available(path: Path | str) -> tuple[bool, str]:
    """
    Verify that the target path's underlying volume is mounted on macOS.
    CRITICAL: Never touch or create directories under /Volumes/<Name> if that
    external volume is not mounted, as macOS would create an empty stub directory
    on the internal SSD.
    """
    p = Path(path).expanduser()
    parts = p.parts
    if len(parts) >= 3 and parts[0] == "/" and parts[1] == "Volumes":
        vol_root = Path("/Volumes") / parts[2]
        if not vol_root.exists():
            return False, f"External volume '{parts[2]}' is not connected ({vol_root} not found)."
        # Handle /Volumes/Macintosh HD symlink to '/'
        if vol_root.is_symlink() and vol_root.resolve() == Path("/"):
            return True, "Internal root volume is mounted."
        if not os.path.ismount(str(vol_root)):
            return False, f"Volume '{parts[2]}' is not mounted at {vol_root}."
        return True, f"External volume '{parts[2]}' is mounted."
    return True, "Internal volume is mounted."


def get_disk_usage_info(path: Path | str) -> dict[str, Any]:
    """Safely inspect disk space for a path without throwing if unmounted."""
    p = Path(path).expanduser()
    mounted, reason = is_volume_available(p)
    if not mounted:
        return {
            "path": str(p),
            "volume_mounted": False,
            "reason": reason,
            "total_bytes": None,
            "used_bytes": None,
            "free_bytes": None,
            "free_gb": None,
            "used_pct": None,
        }

    probe = p
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent

    if not probe.exists():
        return {
            "path": str(p),
            "volume_mounted": False,
            "reason": f"No existing ancestor directory for {p}",
            "total_bytes": None,
            "used_bytes": None,
            "free_bytes": None,
            "free_gb": None,
            "used_pct": None,
        }

    usage = shutil.disk_usage(probe)
    return {
        "path": str(p),
        "volume_mounted": True,
        "reason": reason,
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "free_gb": round(usage.free / (1024**3), 2),
        "used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else 0.0,
    }


def _atomic_write_json(target: Path, data: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def save_config(cfg: AppConfig) -> AppConfig:
    # Always enforce USD base currency in config
    cfg.base_currency = "USD"
    config_path = get_config_path()
    mounted, reason = is_volume_available(config_path)
    if not mounted:
        raise RuntimeError(f"Cannot save config: {reason}")
    _atomic_write_json(config_path, cfg.model_dump())
    return cfg


def load_config() -> AppConfig:
    config_path = get_config_path()
    if config_path.exists():
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        cfg = AppConfig(**raw)
    else:
        cfg = AppConfig(
            database_path=os.environ.get("PPM_DB_PATH") or str(DEFAULT_DB_PATH),
            snapshots_dir=os.environ.get("PPM_SNAPSHOTS_DIR") or str(DEFAULT_SNAPSHOTS_DIR),
            vault_path=str(get_default_vault_path()),
            backup_dir=str(get_default_backup_dir()),
        )
        save_config(cfg)

    cfg.base_currency = "USD"
    return cfg
