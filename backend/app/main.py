from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.ai import router as ai_router
from app.api.calendar import router as calendar_router
from app.api.deadlines import router as deadlines_router
from app.api.directory import router as directory_router
from app.api.documents import router as documents_router
from app.api.financials import router as financials_router
from app.api.forecast import router as forecast_router
from app.api.portfolio import router as portfolio_router
from app.api.system import router as system_router
from app.core.database import get_engine
from app.core.migrations import run_migrations
from app.core.parent_watchdog import start_parent_watchdog_from_env

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

ALLOWED_LOOPBACK_CLIENT_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
ALLOWED_HOST_HEADER_NAMES = frozenset({"127.0.0.1", "localhost", "[::1]"})
SAFE_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_IPV6_HOST_RE = re.compile(r"^\[([^\]]+)\](?::(\d+))?$")
_HOST_PORT_RE = re.compile(r"^([A-Za-z0-9.\-]+)(?::(\d+))?$")


def _parse_host_header(raw_host: str) -> tuple[str, int | None] | None:
    if not raw_host or any(ch.isspace() for ch in raw_host) or any(ch in raw_host for ch in ("@", "/", "\\", "?", "#")):
        return None
    if raw_host.startswith("["):
        m = _IPV6_HOST_RE.match(raw_host)
        if not m:
            return None
        addr = m.group(1).lower()
        if addr != "::1":
            return None
        port = int(m.group(2)) if m.group(2) is not None else None
        if port is not None and not (1 <= port <= 65535):
            return None
        return "[::1]", port

    m = _HOST_PORT_RE.match(raw_host)
    if not m:
        return None
    hostname = m.group(1).lower()
    if hostname not in ("127.0.0.1", "localhost"):
        return None
    port = int(m.group(2)) if m.group(2) is not None else None
    if port is not None and not (1 <= port <= 65535):
        return None
    return hostname, port


def _normalize_loopback_origin(raw_origin: str) -> str | None:
    cleaned = (raw_origin or "").strip().rstrip("/")
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        return None
    hostname = (parsed.hostname or "").lower()
    if hostname not in ("127.0.0.1", "localhost", "::1"):
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    host_part = "[::1]" if hostname == "::1" else hostname
    if port is not None:
        return f"{scheme}://{host_part}:{port}"
    return f"{scheme}://{host_part}"


def _validate_host_and_origin(
    request: Request,
    default_app_port: int,
    allowed_dev_origin: str | None = None,
) -> tuple[bool, str]:
    client_host = request.client.host if request.client else None
    if client_host not in ALLOWED_LOOPBACK_CLIENT_HOSTS:
        return False, "Access restricted strictly to local loopback (127.0.0.1)."

    raw_host = (request.headers.get("host") or "").strip()
    if not raw_host:
        return False, "Blocked request missing required Host header."

    server_tuple = request.scope.get("server")
    is_default_testserver = (
        client_host == "testclient"
        and raw_host.lower() == "testserver"
        and isinstance(server_tuple, (tuple, list))
        and len(server_tuple) >= 2
        and server_tuple[0] == "testserver"
    )

    if not is_default_testserver:
        if (
            isinstance(server_tuple, (tuple, list))
            and len(server_tuple) >= 2
            and server_tuple[0] != "testserver"
            and isinstance(server_tuple[1], int)
            and server_tuple[1] > 0
        ):
            expected_port = int(server_tuple[1])
        else:
            expected_port = default_app_port

        parsed = _parse_host_header(raw_host)
        if parsed is None:
            return False, f"Blocked invalid or non-loopback Host header '{raw_host}' (DNS rebinding protection)."
        _hostname, host_port = parsed
        if expected_port != 80:
            if host_port != expected_port:
                return False, f"Blocked Host header '{raw_host}' with unexpected or missing port (expected {expected_port})."
        elif host_port not in (None, 80):
            return False, f"Blocked Host header '{raw_host}' with unexpected port."

    if request.method.upper() not in SAFE_HTTP_METHODS:
        scheme = (request.url.scheme or "http").lower()
        expected_origin = f"{scheme}://{raw_host.lower()}"
        sec_fetch_site = request.headers.get("sec-fetch-site")
        origin = request.headers.get("origin")
        origin_norm = origin.strip().rstrip("/").lower() if origin is not None else None
        sfs_norm = sec_fetch_site.strip().lower() if sec_fetch_site is not None else None
        is_explicit_dev_origin = bool(allowed_dev_origin and origin_norm == allowed_dev_origin)

        if is_explicit_dev_origin:
            if sfs_norm not in (None, "same-origin", "same-site", "cross-site"):
                return False, f"Blocked dev-origin {request.method} request (Sec-Fetch-Site: {sec_fetch_site})."
        else:
            if sfs_norm is not None and sfs_norm != "same-origin":
                return False, f"Blocked cross-site {request.method} request (Sec-Fetch-Site: {sec_fetch_site})."
            if origin_norm is not None and origin_norm != expected_origin:
                return False, f"Blocked cross-origin {request.method} request (Origin '{origin}' != '{expected_origin}')."
            if sfs_norm is None and origin_norm is None and client_host != "testclient":
                return False, f"Blocked non-GET {request.method} request missing same-origin Origin / Sec-Fetch-Site headers."

    return True, "ok"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_migrations()
    engine = get_engine()
    watchdog = start_parent_watchdog_from_env()
    try:
        yield
    finally:
        if watchdog is not None:
            watchdog.stop()
        engine.dispose()


def create_app(app_port: int | None = None) -> FastAPI:
    resolved_port = app_port or int(os.environ.get("PPM_APP_PORT", "8765"))
    app = FastAPI(
        title="Patent Portfolio Manager",
        version="0.1.0",
        description="Local-first biotech IP portfolio management engine (Phases 0-6)",
        lifespan=lifespan,
    )

    cors_origins = [
        f"http://127.0.0.1:{resolved_port}",
        f"http://localhost:{resolved_port}",
    ]
    dev_origin = _normalize_loopback_origin(os.environ.get("PPM_DEV_ORIGIN", ""))
    if dev_origin:
        cors_origins.append(dev_origin)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register AFTER CORSMiddleware so it executes OUTERMOST on every incoming request.
    @app.middleware("http")
    async def enforce_loopback_host_and_origin(request: Request, call_next):
        ok, detail = _validate_host_and_origin(request, resolved_port, allowed_dev_origin=dev_origin)
        if not ok:
            return JSONResponse(status_code=403, content={"detail": detail})
        return await call_next(request)

    app.include_router(system_router, prefix="/api")
    app.include_router(portfolio_router, prefix="/api")
    app.include_router(deadlines_router, prefix="/api")
    app.include_router(directory_router, prefix="/api")
    app.include_router(documents_router, prefix="/api")
    app.include_router(financials_router, prefix="/api")
    app.include_router(calendar_router, prefix="/api")
    app.include_router(ai_router, prefix="/api")
    app.include_router(forecast_router, prefix="/api")

    frontend_dist = Path(os.environ.get("PPM_FRONTEND_DIST", str(FRONTEND_DIST))).expanduser()
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (frontend_dist / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(frontend_dist.resolve()):
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
