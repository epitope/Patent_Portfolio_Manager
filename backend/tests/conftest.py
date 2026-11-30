from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_engine, get_session_factory
from app.core.migrations import run_migrations
from app.core.vault import initialize_vault
from app.main import create_app
from app.seed.sample_data import seed_all


def _paths_overlap(a: Path, b: Path) -> bool:
    ra = a.expanduser().resolve(strict=False)
    rb = b.expanduser().resolve(strict=False)
    return ra == rb or ra.is_relative_to(rb) or rb.is_relative_to(ra)


def _resolve_outside_project_basetemp(
    project_root: Path | None = None,
    ext_root: Path | None = None,
) -> Path:
    """Return a writable pytest temp root guaranteed to stay outside project_root."""
    proj = (project_root or Path(__file__).resolve().parents[2]).resolve(strict=False)
    candidates: list[Path] = []
    if ext_root is not None:
        if ext_root.is_dir() and os.access(str(ext_root), os.W_OK):
            candidates.append(ext_root / ".ppm_pytest_tmp")
    else:
        for env_key in ("PPM_TEST_TMP_ROOT", "PPM_DATA_ROOT"):
            raw = os.environ.get(env_key, "").strip()
            if raw:
                env_path = Path(raw).expanduser()
                if env_path.is_dir() and os.access(str(env_path), os.W_OK):
                    candidates.append(env_path / ".ppm_pytest_tmp")
    candidates.extend(
        [
            proj.parent / ".ppm_pytest_tmp",
            Path("/tmp/ppm_pytest_tmp"),
            Path.home() / ".cache" / "ppm_pytest_tmp",
        ]
    )
    for cand in candidates:
        parent = cand.parent
        if not _paths_overlap(cand, proj) and parent.is_dir() and os.access(str(parent), os.W_OK):
            return cand
    return Path("/tmp/ppm_pytest_tmp")


def pytest_configure(config: pytest.Config) -> None:
    """
    Ensure pytest's temp root is outside the project directory (even when
    scripts/env.sh sets TMPDIR inside .toolchains/tmp) so backup folder separation
    checks pass cleanly without consuming internal Mac SSD space.
    """
    if not getattr(config.option, "basetemp", None):
        config.option.basetemp = str(_resolve_outside_project_basetemp())


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Create a completely isolated database, config, snapshot dir, vault, and backup dir
    inside pytest's tmp_path so tests never touch the live internal-SSD DB or external vault.
    """
    cfg_path = tmp_path / "app_support" / "config.json"
    db_path = tmp_path / "app_support" / "db" / "test_patents.db"
    snap_dir = tmp_path / "app_support" / "snapshots"
    vault_path = tmp_path / "external_ssd" / "Patent_Vault"
    backup_dir = tmp_path / "external_ssd" / "Patent_Backups"

    monkeypatch.setenv("PPM_CONFIG_PATH", str(cfg_path))
    monkeypatch.setenv("PPM_DB_PATH", str(db_path))
    monkeypatch.setenv("PPM_SNAPSHOTS_DIR", str(snap_dir))
    monkeypatch.setenv("PPM_VAULT_PATH", str(vault_path))
    monkeypatch.setenv("PPM_BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("PPM_ALLOW_EXTERNAL_DB_FOR_TESTS", "1")

    run_migrations(str(db_path))
    get_engine(force_reload=True)

    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        initialize_vault(str(vault_path), db)
        seed_all(db, create_sample_pdfs=True)

    app = create_app()
    client = TestClient(app)
    yield {
        "client": client,
        "db_path": db_path,
        "vault_path": vault_path,
        "backup_dir": backup_dir,
        "cfg_path": cfg_path,
        "tmp_path": tmp_path,
        "SessionFactory": SessionFactory,
    }

    # Cleanup engine handles before tmp_path teardown
    eng = get_engine()
    eng.dispose()
