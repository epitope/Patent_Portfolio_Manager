from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.network_guard import (
    scan_cloud_ai_indicators,
    scan_telemetry_and_analytics_indicators,
)
from app.core.parent_watchdog import ParentPidWatchdog, is_parent_alive, parse_parent_pid
from app.main import create_app


def test_env_sh_redirects_rust_cargo_target_to_external_ssd():
    project_root = Path(__file__).resolve().parents[2]
    env_text = (project_root / "scripts" / "env.sh").read_text(encoding="utf-8")

    for var_name in (
        "PPM_PROJECT_ROOT",
        "PPM_TOOLCHAINS_DIR",
        "RUSTUP_HOME",
        "CARGO_HOME",
        "CARGO_TARGET_DIR",
        "UV_CACHE_DIR",
        "npm_config_cache",
        "TMPDIR",
    ):
        assert var_name in env_text, f"Missing toolchains redirect for {var_name} in scripts/env.sh"
    assert "/Volumes/" not in env_text


def test_tauri_config_and_cargo_have_zero_updater_telemetry_or_cloud_ai():
    project_root = Path(__file__).resolve().parents[2]
    tauri_dir = project_root / "src-tauri"
    cargo_toml = (tauri_dir / "Cargo.toml").read_text(encoding="utf-8")
    tauri_conf = json.loads((tauri_dir / "tauri.conf.json").read_text(encoding="utf-8"))
    caps = json.loads((tauri_dir / "capabilities" / "default.json").read_text(encoding="utf-8"))
    fallback_html = (tauri_dir / "fallback" / "index.html").read_text(encoding="utf-8")

    # Zero updater, telemetry, or HTTP plugins
    lower_cargo = cargo_toml.lower()
    assert "updater" not in lower_cargo
    assert "telemetry" not in lower_cargo
    assert "reqwest" not in lower_cargo
    assert "tauri-plugin-http" not in lower_cargo

    # Tauri config must bind strictly locally, have no updater endpoints, and enforce restrictive CSP
    conf_text = json.dumps(tauri_conf).lower()
    assert "updater" not in conf_text
    assert "createupdaterartifacts" not in conf_text
    csp = tauri_conf["app"]["security"]["csp"]
    assert "default-src 'self'" in csp
    assert "http://127.0.0.1:*" in csp
    assert "https://*" not in csp

    # Minimal capability grant (no fs:allow-*, shell:allow-*, or http:allow-*)
    assert caps["permissions"] == ["core:default"]

    # Local fallback HTML must contain zero external asset URLs
    assert "https://" not in fallback_html
    assert "http://" not in fallback_html
    assert "External Drive Disconnected" in fallback_html
    assert "Retry Connection" in fallback_html


def test_network_audit_passes_including_tauri_wrapper(isolated_env):
    project_root = Path(__file__).resolve().parents[2]
    cloud_found, cloud_findings = scan_cloud_ai_indicators(project_root=project_root)
    tel_found, tel_findings = scan_telemetry_and_analytics_indicators(project_root=project_root)
    assert cloud_found is False, f"Unexpected cloud AI findings: {cloud_findings}"
    assert tel_found is False, f"Unexpected telemetry findings: {tel_findings}"

    audit = isolated_env["client"].get("/api/system/network-audit").json()
    assert audit["cloud_ai_present"] is False
    assert audit["telemetry_or_analytics_present"] is False
    assert audit["external_cdn_assets_present"] is False


def test_frontend_dist_env_override_preserves_csrf_protection(
    isolated_env, tmp_path: Path, monkeypatch
):
    custom_dist = tmp_path / "custom_dist"
    (custom_dist / "assets").mkdir(parents=True)
    (custom_dist / "index.html").write_text("<html><body>Custom Dist OK</body></html>", encoding="utf-8")

    monkeypatch.setenv("PPM_FRONTEND_DIST", str(custom_dist))
    app = create_app(app_port=8765)
    client = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 51234))

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "Custom Dist OK" in root_resp.text

    # Strict cross-site CSRF protection remains enforced
    bad_post = client.post(
        "/api/families",
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
        json={"internal_ref": "PF-999", "title": "Blocked"},
    )
    assert bad_post.status_code == 403


def test_health_reports_port_fallback_warning_when_not_on_preferred_port(
    isolated_env, monkeypatch
):
    healthy = isolated_env["client"].get("/api/health").json()
    assert healthy["runtime"]["preferred_port"] == 8765
    assert healthy["runtime"]["active_port"] == 8765
    assert healthy["runtime"]["using_fallback_port"] is False
    assert healthy["runtime"]["port_warning"] is None

    monkeypatch.setenv("PPM_PREFERRED_PORT", "8765")
    monkeypatch.setenv("PPM_APP_PORT", "54321")
    monkeypatch.delenv("PPM_PORT_FALLBACK_WARNING", raising=False)
    fallback_app = create_app(app_port=54321)
    fallback_client = TestClient(
        fallback_app, base_url="http://127.0.0.1:54321", client=("127.0.0.1", 51235)
    )

    fallback_health = fallback_client.get("/api/health").json()
    rt = fallback_health["runtime"]
    assert rt["preferred_port"] == 8765
    assert rt["active_port"] == 54321
    assert rt["using_fallback_port"] is True
    assert rt["port_warning"] is not None
    assert "another copy" in rt["port_warning"].lower()
    assert "google calendar" in rt["port_warning"].lower()


def test_parent_pid_watchdog_unit_detects_reparenting_and_dead_pid():
    assert parse_parent_pid(None) is None
    assert parse_parent_pid("") is None
    assert parse_parent_pid("1") is None
    assert parse_parent_pid("-10") is None
    assert parse_parent_pid("not-a-pid") is None
    assert parse_parent_pid("4242") == 4242

    current_pid = os.getpid()
    assert is_parent_alive(current_pid) is True
    # If initial_ppid == parent_pid while os.getppid() != parent_pid, reparenting occurred
    assert is_parent_alive(current_pid, initial_ppid=current_pid) is False

    alive_flag = True
    dead_event = threading.Event()
    wd = ParentPidWatchdog(
        current_pid,
        poll_interval=0.05,
        on_parent_dead=dead_event.set,
        alive_checker=lambda _pid, _ppid: alive_flag,
    )
    wd.start()
    try:
        assert dead_event.wait(timeout=0.15) is False
        alive_flag = False
        assert dead_event.wait(timeout=1.5) is True
    finally:
        wd.stop()


def test_parent_pid_watchdog_exits_uvicorn_when_parent_force_killed(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parents[1]
    cfg_path = tmp_path / "runtime_config.json"
    db_path = tmp_path / "watchdog_test.db"
    snapshots_dir = tmp_path / "snapshots"
    vault_dir = tmp_path / "vault"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    vault_dir.mkdir(parents=True, exist_ok=True)
    pid_file = tmp_path / "uvicorn.pid"
    launcher_script = tmp_path / "parent_launcher.py"

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    launcher_script.write_text(
        "\n".join(
            [
                "import os, subprocess, sys, time",
                "from pathlib import Path",
                f"backend_dir = {str(backend_dir)!r}",
                f"pid_file = Path({str(pid_file)!r})",
                "env = os.environ.copy()",
                "env['PPM_PARENT_PID'] = str(os.getpid())",
                "env['PPM_PARENT_POLL_INTERVAL'] = '0.1'",
                "env['PPM_PARENT_SHUTDOWN_GRACE_SECONDS'] = '2.0'",
                "proc = subprocess.Popen(",
                f"    [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', {str(port)!r}],",
                "    cwd=backend_dir,",
                "    env=env,",
                "    stdin=subprocess.DEVNULL,",
                "    stdout=subprocess.DEVNULL,",
                "    stderr=subprocess.DEVNULL,",
                ")",
                "pid_file.write_text(str(proc.pid), encoding='utf-8')",
                "while True:",
                "    time.sleep(1.0)",
            ]
        ),
        encoding="utf-8",
    )

    env = os.environ.copy()
    env.update(
        {
            "PPM_CONFIG_PATH": str(cfg_path),
            "PPM_DB_PATH": str(db_path),
            "PPM_SNAPSHOTS_DIR": str(snapshots_dir),
            "PPM_VAULT_PATH": str(vault_dir),
            "PPM_ALLOW_EXTERNAL_DB_FOR_TESTS": "1",
            "PPM_APP_PORT": str(port),
            "PPM_PREFERRED_PORT": str(port),
            "PPM_NO_BROWSER": "1",
        }
    )

    parent_proc = subprocess.Popen(
        [sys.executable, str(launcher_script)],
        cwd=str(backend_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    uvicorn_pid: int | None = None
    try:
        deadline = time.time() + 15.0
        healthy = False
        while time.time() < deadline:
            if pid_file.exists():
                raw_pid = pid_file.read_text(encoding="utf-8").strip()
                if raw_pid.isdigit():
                    uvicorn_pid = int(raw_pid)
            if uvicorn_pid is not None:
                try:
                    resp = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.0)
                    if resp.status_code == 200:
                        healthy = True
                        break
                except Exception:
                    pass
            time.sleep(0.15)

        assert healthy is True, "Timed out waiting for isolated uvicorn subprocess to start"
        assert uvicorn_pid is not None and uvicorn_pid != parent_proc.pid

        # Force-kill parent (SIGKILL) and reap it as macOS launchd would on Force Quit
        parent_proc.kill()
        parent_proc.wait(timeout=5)

        exit_deadline = time.time() + 8.0
        exited = False
        while time.time() < exit_deadline:
            try:
                os.kill(uvicorn_pid, 0)
            except ProcessLookupError:
                exited = True
                break
            time.sleep(0.1)

        assert exited is True, f"uvicorn PID {uvicorn_pid} stayed alive after parent SIGKILL"
    finally:
        if parent_proc.poll() is None:
            parent_proc.kill()
            parent_proc.wait(timeout=5)
        if uvicorn_pid is not None:
            try:
                os.kill(uvicorn_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

