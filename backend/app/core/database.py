from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import (
    AppConfig,
    ensure_internal_ssd_db_path,
    is_volume_available,
    load_config,
    save_config,
)


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_active_db_path: str | None = None


def _configure_sqlite_connection(dbapi_connection: sqlite3.Connection, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute("PRAGMA synchronous = FULL;")
    cursor.execute("PRAGMA busy_timeout = 5000;")
    cursor.close()


def verify_or_register_database_identity(db_path: Path | str, create_if_missing_in_db: bool = True) -> str:
    """
    Prevent silent creation or switching to an unintended SQLite database.
    Checks app_settings['database_id'] against config.json's expected_database_id.
    """
    p = Path(db_path).expanduser()
    cfg = load_config()
    if cfg.expected_database_id and not p.exists():
        raise RuntimeError(
            f"Expected SQLite database missing at {p} (expected_database_id={cfg.expected_database_id}). "
            "Refusing to silently create an empty replacement database."
        )
    if not p.exists():
        raise FileNotFoundError(f"Database file not found at {p}")

    conn = sqlite3.connect(str(p), timeout=15)
    try:
        cur = conn.cursor()
        has_settings = cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_settings';"
        ).fetchone()
        if not has_settings:
            if cfg.expected_database_id:
                raise RuntimeError(
                    f"Database at {p} is missing schema/app_settings while expected_database_id={cfg.expected_database_id}."
                )
            return ""
        row = cur.execute("SELECT value FROM app_settings WHERE key = 'database_id';").fetchone()
        actual_id = row[0] if row else None
        if cfg.expected_database_id:
            if actual_id != cfg.expected_database_id:
                raise RuntimeError(
                    f"Database identity mismatch at {p}: expected '{cfg.expected_database_id}', found '{actual_id}'. "
                    "Refusing to silently switch to an unintended database."
                )
            return actual_id
        if actual_id is None:
            if not create_if_missing_in_db:
                return ""
            actual_id = str(uuid.uuid4())
            now_iso = datetime.now(timezone.utc).isoformat()
            cur.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES ('database_id', ?, ?);",
                (actual_id, now_iso),
            )
            conn.commit()
        cfg.expected_database_id = actual_id
        save_config(cfg)
        return actual_id
    finally:
        conn.close()


def build_engine(db_path: Path | str) -> Engine:
    p = Path(db_path).expanduser()
    ensure_internal_ssd_db_path(p)
    mounted, reason = is_volume_available(p)
    if not mounted:
        raise RuntimeError(f"Database path unavailable: {reason}")
    cfg = load_config()
    if cfg.expected_database_id and str(p) == str(Path(cfg.database_path).expanduser()):
        if not p.exists():
            raise RuntimeError(
                f"Expected SQLite database missing at {p} (expected_database_id={cfg.expected_database_id}). "
                "Refusing to silently create an empty replacement database."
            )
        verify_or_register_database_identity(p, create_if_missing_in_db=False)
    p.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{p}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )
    event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


def get_engine(force_reload: bool = False) -> Engine:
    global _engine, _SessionLocal, _active_db_path
    cfg = load_config()
    if force_reload or _engine is None or _active_db_path != cfg.database_path:
        if _engine is not None:
            _engine.dispose()
        _engine = build_engine(cfg.database_path)
        _SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False, future=True)
        _active_db_path = cfg.database_path
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    SessionFactory = get_session_factory()
    db = SessionFactory()
    try:
        yield db
    finally:
        db.close()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_integrity_check(engine: Engine | None = None) -> dict[str, Any]:
    eng = engine or get_engine()
    with eng.connect() as conn:
        raw = conn.connection.driver_connection
        assert raw is not None
        cur = raw.cursor()
        integrity_rows = [row[0] for row in cur.execute("PRAGMA integrity_check;").fetchall()]
        fk_rows = [dict(zip(["table", "rowid", "parent", "fkid"], row)) for row in cur.execute("PRAGMA foreign_key_check;").fetchall()]
        journal_mode = cur.execute("PRAGMA journal_mode;").fetchone()[0]
        synchronous = cur.execute("PRAGMA synchronous;").fetchone()[0]
        foreign_keys = cur.execute("PRAGMA foreign_keys;").fetchone()[0]
        cur.close()

    ok = integrity_rows == ["ok"] and len(fk_rows) == 0 and foreign_keys == 1
    return {
        "ok": ok,
        "integrity_check": integrity_rows,
        "foreign_key_violations": fk_rows,
        "journal_mode": journal_mode,
        "synchronous": synchronous,
        "foreign_keys": foreign_keys,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def create_db_snapshot(source_db_path: Path | str, destination_path: Path | str) -> dict[str, Any]:
    src_path = Path(source_db_path).expanduser()
    dst_path = Path(destination_path).expanduser()

    mounted, reason = is_volume_available(dst_path)
    if not mounted:
        raise RuntimeError(f"Snapshot destination unavailable: {reason}")
    if not src_path.exists():
        raise FileNotFoundError(f"Source database not found at {src_path}")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst_path.with_suffix(".db.tmp")
    if tmp_dst.exists():
        tmp_dst.unlink()

    src_conn = sqlite3.connect(str(src_path), timeout=15)
    dst_conn = sqlite3.connect(str(tmp_dst), timeout=15)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    # Verify snapshot integrity before committing atomic rename
    verify_conn = sqlite3.connect(str(tmp_dst), timeout=15)
    try:
        cur = verify_conn.cursor()
        cur.execute("PRAGMA foreign_keys = ON;")
        integrity = [r[0] for r in cur.execute("PRAGMA integrity_check;").fetchall()]
        fk_violations = cur.execute("PRAGMA foreign_key_check;").fetchall()
        cur.close()
    finally:
        verify_conn.close()

    if integrity != ["ok"] or fk_violations:
        tmp_dst.unlink(missing_ok=True)
        raise RuntimeError(f"Snapshot failed integrity verification: integrity={integrity}, fk={fk_violations}")

    os.replace(tmp_dst, dst_path)
    return {
        "snapshot_path": str(dst_path),
        "size_bytes": dst_path.stat().st_size,
        "sha256": sha256_file(dst_path),
        "integrity_ok": True,
    }


def migrate_database_location(new_db_path_str: str) -> dict[str, Any]:
    cfg: AppConfig = load_config()
    current_path = Path(cfg.database_path).expanduser()
    new_path = Path(new_db_path_str).expanduser()

    if new_path.resolve() == current_path.resolve():
        raise ValueError("New database path is identical to the current database path.")

    ensure_internal_ssd_db_path(new_path)
    mounted, reason = is_volume_available(new_path)
    if not mounted:
        raise RuntimeError(f"Target location unavailable: {reason}")

    new_path.parent.mkdir(parents=True, exist_ok=True)
    # Test writability
    probe = new_path.parent / ".ppm_write_probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise RuntimeError(f"Target directory {new_path.parent} is not writable: {exc}") from exc

    current_size = current_path.stat().st_size if current_path.exists() else 0
    free_bytes = shutil.disk_usage(new_path.parent).free
    required = max(current_size * 2, 10 * 1024 * 1024)
    if free_bytes < required:
        raise RuntimeError(
            f"Insufficient free space at destination ({free_bytes} bytes free, need at least {required} bytes)."
        )

    # Flush current engine and create verified snapshot at new location
    if _engine is not None:
        _engine.dispose()

    snap = create_db_snapshot(current_path, new_path)

    # Update config atomically and reload engine
    cfg.database_path = str(new_path)
    save_config(cfg)
    new_engine = get_engine(force_reload=True)
    integrity = run_integrity_check(new_engine)
    if not integrity["ok"]:
        raise RuntimeError("Relocated database failed post-switch integrity check.")

    return {
        "previous_database_path": str(current_path),
        "new_database_path": str(new_path),
        "sha256": snap["sha256"],
        "size_bytes": snap["size_bytes"],
        "integrity": integrity,
        "note": "Previous database file was preserved untouched as a safety fallback.",
    }
