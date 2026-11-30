from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse


class _MockState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.auth_codes: dict[str, dict[str, Any]] = {}
        self.valid_access_tokens: set[str] = set()
        self.valid_refresh_tokens: set[str] = set()
        self.events: dict[str, dict[str, dict[str, Any]]] = {}
        self.event_counter = 0
        self.simulate_revoked = False
        self.simulate_network_error = False


class MockGoogleCalendarServer:
    """
    Strictly local loopback (127.0.0.1) mock Google OAuth 2.0 (PKCE) & Calendar API v3 server
    used exclusively in isolated automated tests and local Phase 4 UAT.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.state = _MockState()
        server_state = self.state

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
                return

            def _read_body(self) -> bytes:
                length = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(length) if length > 0 else b""

            def _send_json(self, code: int, payload: Any) -> None:
                data = json.dumps(payload).encode("utf-8") if payload is not None else b""
                self.send_response(code)
                if payload is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if data:
                    self.wfile.write(data)

            def _send_html(self, code: int, body: str) -> None:
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _record(self, raw: bytes, body_json: Any = None) -> dict[str, Any]:
                parsed = urlparse(self.path)
                entry = {
                    "method": self.command,
                    "path": parsed.path,
                    "query": parse_qs(parsed.query),
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body_raw": raw.decode("utf-8", errors="replace"),
                    "body_json": body_json,
                }
                with server_state.lock:
                    server_state.requests.append(entry)
                return entry

            def _check_bearer(self) -> bool:
                auth = self.headers.get("Authorization") or ""
                if not auth.startswith("Bearer "):
                    return False
                tok = auth[len("Bearer ") :].strip()
                with server_state.lock:
                    return (not server_state.simulate_revoked) and (tok in server_state.valid_access_tokens)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                qs = parse_qs(parsed.query)
                self._record(b"")

                if parsed.path == "/o/oauth2/v2/auth":
                    client_id = (qs.get("client_id") or [""])[0]
                    redirect_uri = (qs.get("redirect_uri") or [""])[0]
                    state_val = (qs.get("state") or [""])[0]
                    scope = (qs.get("scope") or [""])[0]
                    challenge = (qs.get("code_challenge") or [""])[0]
                    code = f"mock_auth_code_{secrets.token_urlsafe(8)}"
                    with server_state.lock:
                        server_state.auth_codes[code] = {
                            "client_id": client_id,
                            "redirect_uri": redirect_uri,
                            "state": state_val,
                            "scope": scope,
                            "code_challenge": challenge,
                        }
                    page = f"""<!doctype html>
<html>
<head><title>Local Mock Google OAuth Consent</title></head>
<body style="font-family: -apple-system, sans-serif; background: #f8fafc; padding: 40px;">
  <div style="max-width: 480px; margin: 0 auto; background: #fff; border: 1px solid #cbd5e1; border-radius: 12px; padding: 24px;">
    <h1 style="font-size: 18px; margin: 0 0 8px;">Local Test OAuth Consent (127.0.0.1)</h1>
    <p style="font-size: 13px; color: #475569;">Simulated consent for client <code>{html.escape(client_id)}</code></p>
    <p style="font-size: 12px; color: #0f766e;">Requested scope: <code>{html.escape(scope)}</code></p>
    <form action="/o/oauth2/v2/auth/approve" method="post" style="margin-top: 20px; display: flex; gap: 10px;">
      <input type="hidden" name="code" value="{html.escape(code)}" />
      <button id="approve-google-consent" type="submit" style="background: #0f766e; color: #fff; border: none; border-radius: 8px; padding: 10px 16px; font-weight: 600; cursor: pointer;">
        Approve Google Calendar Access
      </button>
    </form>
  </div>
</body>
</html>"""
                    self._send_html(200, page)
                    return

                if parsed.path.startswith("/calendar/v3/calendars/") and parsed.path.endswith("/events"):
                    with server_state.lock:
                        net_err = server_state.simulate_network_error
                    if net_err:
                        self._send_json(503, {"error": {"code": 503, "message": "Simulated Google network outage"}})
                        return
                    if not self._check_bearer():
                        self._send_json(401, {"error": {"code": 401, "message": "Invalid Credentials / Revoked"}})
                        return

                    parts = parsed.path.split("/")
                    cal_id = unquote(parts[4])
                    show_deleted = (qs.get("showDeleted") or ["true"])[0].lower() == "true"
                    ext_filters = qs.get("privateExtendedProperty") or []

                    with server_state.lock:
                        all_events = list(server_state.events.get(cal_id, {}).values())

                    matched = []
                    for ev in all_events:
                        if not show_deleted and ev.get("status") == "cancelled":
                            continue
                        priv = (ev.get("extendedProperties") or {}).get("private") or {}
                        ok = True
                        for expr in ext_filters:
                            if "=" not in expr:
                                ok = False
                                break
                            k, v = expr.split("=", 1)
                            if str(priv.get(k)) != v:
                                ok = False
                                break
                        if ok:
                            matched.append(ev)

                    self._send_json(200, {"kind": "calendar#events", "items": matched})
                    return

                self._send_json(404, {"error": "Not found"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                raw = self._read_body()
                ct = (self.headers.get("Content-Type") or "").lower()

                if parsed.path == "/o/oauth2/v2/auth/approve":
                    form = parse_qs(raw.decode("utf-8", errors="replace"))
                    code = (form.get("code") or [""])[0]
                    with server_state.lock:
                        info = server_state.auth_codes.get(code)
                    if not info:
                        self._send_html(400, "<h1>Invalid code</h1>")
                        return
                    sep = "&" if "?" in info["redirect_uri"] else "?"
                    dest = f"{info['redirect_uri']}{sep}{urlencode({'code': code, 'state': info['state']})}"
                    self.send_response(302)
                    self.send_header("Location", dest)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                if parsed.path == "/token":
                    self._record(raw)
                    form = parse_qs(raw.decode("utf-8", errors="replace"))
                    grant_type = (form.get("grant_type") or [""])[0]

                    if grant_type == "authorization_code":
                        code = (form.get("code") or [""])[0]
                        verifier = (form.get("code_verifier") or [""])[0]
                        with server_state.lock:
                            info = server_state.auth_codes.pop(code, None)
                        if not info:
                            self._send_json(400, {"error": "invalid_grant"})
                            return
                        expected_ch = (
                            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                            .decode("ascii")
                            .rstrip("=")
                        )
                        if expected_ch != info["code_challenge"]:
                            self._send_json(400, {"error": "invalid_grant", "error_description": "PKCE mismatch"})
                            return
                        access = f"mock_access_{secrets.token_urlsafe(10)}"
                        refresh = f"mock_refresh_{secrets.token_urlsafe(10)}"
                        with server_state.lock:
                            server_state.valid_access_tokens.add(access)
                            server_state.valid_refresh_tokens.add(refresh)
                        self._send_json(
                            200,
                            {
                                "access_token": access,
                                "refresh_token": refresh,
                                "expires_in": 3600,
                                "token_type": "Bearer",
                                "scope": info["scope"],
                                "account_label": "fictional.ip@samplebio.example",
                            },
                        )
                        return

                    if grant_type == "refresh_token":
                        refresh = (form.get("refresh_token") or [""])[0]
                        with server_state.lock:
                            ok = (not server_state.simulate_revoked) and (refresh in server_state.valid_refresh_tokens)
                        if not ok:
                            self._send_json(400, {"error": "invalid_grant"})
                            return
                        access = f"mock_access_{secrets.token_urlsafe(10)}"
                        with server_state.lock:
                            server_state.valid_access_tokens.add(access)
                        self._send_json(
                            200,
                            {
                                "access_token": access,
                                "expires_in": 3600,
                                "token_type": "Bearer",
                            },
                        )
                        return

                    self._send_json(400, {"error": "unsupported_grant_type"})
                    return

                if parsed.path == "/revoke":
                    self._record(raw)
                    form = parse_qs(raw.decode("utf-8", errors="replace"))
                    tok = (form.get("token") or [""])[0]
                    with server_state.lock:
                        server_state.valid_access_tokens.discard(tok)
                        server_state.valid_refresh_tokens.discard(tok)
                    self._send_json(200, {})
                    return

                if parsed.path.startswith("/calendar/v3/calendars/") and parsed.path.endswith("/events"):
                    body_json = json.loads(raw.decode("utf-8")) if "json" in ct and raw else None
                    self._record(raw, body_json=body_json)
                    with server_state.lock:
                        net_err = server_state.simulate_network_error
                    if net_err:
                        self._send_json(503, {"error": {"code": 503, "message": "Simulated Google network outage"}})
                        return
                    if not self._check_bearer():
                        self._send_json(401, {"error": {"code": 401, "message": "Revoked"}})
                        return
                    cal_id = unquote(parsed.path.split("/")[4])
                    with server_state.lock:
                        server_state.event_counter += 1
                        ev_id = f"gcal_evt_{server_state.event_counter}"
                        stored = {"id": ev_id, "status": "confirmed", **(body_json or {})}
                        server_state.events.setdefault(cal_id, {})[ev_id] = stored
                    self._send_json(200, stored)
                    return

                self._record(raw)
                self._send_json(404, {"error": "Not found"})

            def do_PUT(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                raw = self._read_body()
                body_json = json.loads(raw.decode("utf-8")) if raw else {}
                self._record(raw, body_json=body_json)

                if parsed.path.startswith("/calendar/v3/calendars/") and "/events/" in parsed.path:
                    with server_state.lock:
                        net_err = server_state.simulate_network_error
                    if net_err:
                        self._send_json(503, {"error": {"code": 503, "message": "Simulated network error"}})
                        return
                    if not self._check_bearer():
                        self._send_json(401, {"error": {"code": 401, "message": "Revoked"}})
                        return
                    parts = parsed.path.split("/")
                    cal_id = unquote(parts[4])
                    ev_id = unquote(parts[6])
                    with server_state.lock:
                        cal_map = server_state.events.setdefault(cal_id, {})
                        if ev_id not in cal_map or cal_map[ev_id].get("status") == "cancelled":
                            self._send_json(404, {"error": {"code": 404, "message": "Event not found"}})
                            return
                        updated = {"id": ev_id, "status": "confirmed", **body_json}
                        cal_map[ev_id] = updated
                    self._send_json(200, updated)
                    return

                self._send_json(404, {"error": "Not found"})

            def do_DELETE(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                self._record(b"")
                if parsed.path.startswith("/calendar/v3/calendars/") and "/events/" in parsed.path:
                    with server_state.lock:
                        net_err = server_state.simulate_network_error
                    if net_err:
                        self._send_json(503, {"error": {"code": 503, "message": "Simulated network error"}})
                        return
                    if not self._check_bearer():
                        self._send_json(401, {"error": {"code": 401, "message": "Revoked"}})
                        return
                    parts = parsed.path.split("/")
                    cal_id = unquote(parts[4])
                    ev_id = unquote(parts[6])
                    with server_state.lock:
                        cal_map = server_state.events.get(cal_id, {})
                        if ev_id not in cal_map:
                            self._send_json(404, {"error": {"code": 404, "message": "Event not found"}})
                            return
                        cal_map[ev_id]["status"] = "cancelled"
                    self._send_json(204, None)
                    return

                self._send_json(404, {"error": "Not found"})

        self._httpd = ThreadingHTTPServer((host, port), Handler)
        self.base_url = f"http://{self._httpd.server_address[0]}:{self._httpd.server_address[1]}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def start(self) -> "MockGoogleCalendarServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def active_events(self, calendar_id: str = "primary") -> list[dict[str, Any]]:
        with self.state.lock:
            return [
                dict(ev)
                for ev in self.state.events.get(calendar_id, {}).values()
                if ev.get("status") != "cancelled"
            ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Local loopback mock Google OAuth & Calendar server for Phase 4 UAT")
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    srv = MockGoogleCalendarServer(host="127.0.0.1", port=args.port).start()
    print(f"Mock Google Calendar server listening at {srv.base_url}", flush=True)
    try:
        srv._thread.join()
    except KeyboardInterrupt:
        srv.stop()


if __name__ == "__main__":
    main()
