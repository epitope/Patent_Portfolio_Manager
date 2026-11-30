from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import ensure_internal_ssd_db_path, is_volume_available, load_config
from app.core.database import create_db_snapshot, verify_or_register_database_identity

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def run_migrations(db_path_override: str | None = None) -> None:
    cfg = load_config()
    db_path = Path(db_path_override or cfg.database_path).expanduser()

    ensure_internal_ssd_db_path(db_path)
    mounted, reason = is_volume_available(db_path)
    if not mounted:
        raise RuntimeError(f"Cannot migrate database; location unavailable: {reason}")

    if cfg.expected_database_id and (db_path_override is None or str(db_path) == str(Path(cfg.database_path).expanduser())):
        if not db_path.exists() or db_path.stat().st_size == 0:
            raise RuntimeError(
                f"Expected SQLite database missing or empty at {db_path} (expected_database_id={cfg.expected_database_id}). "
                "Refusing to silently initialize an empty replacement database."
            )
        verify_or_register_database_identity(db_path, create_if_missing_in_db=False)

    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Create pre-migration safety snapshot if an existing DB already has data
    if db_path.exists() and db_path.stat().st_size > 0 and db_path_override is None:
        snap_dir = Path(cfg.snapshots_dir).expanduser()
        snap_mounted, _ = is_volume_available(snap_dir)
        if snap_mounted:
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            create_db_snapshot(db_path, snap_dir / f"pre_migration_{ts}.db")

    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(alembic_cfg, "head")
    verify_or_register_database_identity(db_path, create_if_missing_in_db=True)
