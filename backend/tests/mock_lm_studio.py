from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class MockLMState:
    mode: str = "online"  # "online" | "empty_models" | "error_500" | "unparseable_deadline_date" | "invalid_json" | "slow_timeout" | "models_timeout"
    slow_delay_seconds: float = 0.6
    model_id: str = "qwen2.5-14b-instruct-local"
    requests: list[dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class MockLMStudioServer:
    """
    Lightweight loopback-only (127.0.0.1) mock server implementing LM Studio's
    /v1/models and /v1/chat/completions HTTP JSON endpoints for deterministic tests and UAT.
    """

    def __init__(self) -> None:
        self.state = MockLMState()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> "MockLMStudioServer":
        state = self.state

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status: int, data: Any) -> None:
                body = json.dumps(data).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _record(self, body_json: Any = None) -> None:
                with state.lock:
                    state.requests.append(
                        {
                            "method": self.command,
                            "path": self.path,
                            "body_json": body_json,
                        }
                    )

            def do_GET(self) -> None:  # noqa: N802
                self._record()
                if self.path == "/v1/models":
                    if state.mode == "models_timeout":
                        time.sleep(2.4)
                    if state.mode == "empty_models":
                        self._send_json(200, {"object": "list", "data": []})
                        return
                    if state.mode == "error_500":
                        self._send_json(500, {"error": "Mock LM Studio internal error"})
                        return
                    self._send_json(
                        200,
                        {
                            "object": "list",
                            "data": [
                                {"id": state.model_id, "object": "model", "owned_by": "local-lm-studio"},
                                {"id": "mistral-7b-instruct-local", "object": "model", "owned_by": "local-lm-studio"},
                            ],
                        },
                    )
                    return
                self._send_json(404, {"error": f"Unknown GET path {self.path}"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                body = json.loads(raw.decode("utf-8"))
                self._record(body)

                if self.path != "/v1/chat/completions":
                    self._send_json(404, {"error": f"Unknown POST path {self.path}"})
                    return

                if state.mode == "error_500":
                    self._send_json(500, {"error": "Simulated local inference failure"})
                    return

                if state.mode == "slow_timeout":
                    time.sleep(state.slow_delay_seconds)

                if state.mode == "invalid_json":
                    self._send_json(
                        200,
                        {
                            "id": "chatcmpl-invalid-json",
                            "object": "chat.completion",
                            "model": str(body.get("model") or state.model_id),
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {
                                        "role": "assistant",
                                        "content": "Sorry, I cannot format this as structured output right now — here is plain prose instead.",
                                    },
                                    "finish_reason": "stop",
                                }
                            ],
                        },
                    )
                    return

                if state.mode == "unparseable_deadline_date":
                    unparseable_reply = {
                        "summary_markdown": "Found response requirement with relative period.",
                        "citations": [{"page": 1, "quote": "Respond within three months of notification", "note": "No calendar date"}],
                        "extracted_deadlines": [
                            {
                                "title": "Response Deadline Missing Exact Calendar Date",
                                "due_date": "TBD - 3 months from mailing",
                                "classification": "statutory_extendable",
                                "page": 1,
                                "source_quote": "Respond within three months of notification",
                                "confidence_note": "Date text was relative and could not be parsed.",
                            }
                        ],
                        "extracted_quotation": None,
                    }
                    self._send_json(
                        200,
                        {
                            "id": "chatcmpl-unparseable-date",
                            "object": "chat.completion",
                            "model": str(body.get("model") or state.model_id),
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {"role": "assistant", "content": json.dumps(unparseable_reply)},
                                    "finish_reason": "stop",
                                }
                            ],
                        },
                    )
                    return

                messages = body.get("messages") or []
                prompt_text = "\n".join(str(m.get("content") or "") for m in messages)
                low = prompt_text.lower()

                if "email content" in low or "extract all quotation" in low or "extract_quotation" in low or "fee quotation" in low:
                    if "cascadia" in low:
                        response_obj = {
                            "summary_markdown": "Extracted fictional Cascadia Biotech IP LLP EPO regional phase fee estimate (EUR 3,350.00 total) from counsel correspondence.",
                            "citations": [
                                {
                                    "page": 1,
                                    "quote": "EPO Regional Phase Fee Quote: Official Fee EUR 2,200.00 + Attorney Fee EUR 1,150.00",
                                    "note": "Extracted from email body",
                                }
                            ],
                            "extracted_deadlines": [
                                {
                                    "title": "Confirm EPO Regional Phase Instructions with Cascadia (AI Draft)",
                                    "due_date": "2027-01-25",
                                    "classification": "statutory_non_extendable",
                                    "page": 1,
                                    "source_quote": "Please confirm instructions by 2027-01-25",
                                    "confidence_note": "Extracted from email body — requires manual verification",
                                }
                            ],
                            "extracted_quotation": {
                                "law_firm_name": "Cascadia Biotech IP LLP",
                                "attorney_name": "Elena Rostova",
                                "jurisdiction_code": "EPO",
                                "stage": "Regional Phase & Divisional",
                                "quote_reference": "CB-EPO-2026-335",
                                "quote_date": "2026-11-15",
                                "valid_until": "2027-02-15",
                                "currency": "EUR",
                                "line_items": [
                                    {
                                        "fee_category": "official_fee",
                                        "description": "EPO Filing & Exam Official Fees (Fictional Quote B)",
                                        "amount_original": 2200.0,
                                    },
                                    {
                                        "fee_category": "attorney_fee",
                                        "description": "EPO Entry & Coordination Attorney Fee",
                                        "amount_original": 1150.0,
                                    },
                                ],
                                "notes": "Alternative fictional quote extracted via local LM Studio",
                                "source_quote": "Total Estimate: EUR 3,350.00",
                            },
                        }
                    elif "pacific rim" in low or "sgd" in low:
                        response_obj = {
                            "summary_markdown": "Extracted fictional Pacific Rim IP Associates Singapore IPOS fee estimate (SGD 2,750.00 total).",
                            "citations": [
                                {"page": 1, "quote": "Total IPOS Examination Quote: SGD 2,750.00", "note": "Email quote"}
                            ],
                            "extracted_deadlines": [],
                            "extracted_quotation": {
                                "law_firm_name": "Pacific Rim IP Associates",
                                "attorney_name": "Wei Ming Tan",
                                "jurisdiction_code": "IPOS",
                                "stage": "Examination Request",
                                "quote_reference": "PRIP-SG-2026-09",
                                "quote_date": "2026-11-10",
                                "valid_until": "2027-01-31",
                                "currency": "SGD",
                                "line_items": [
                                    {"fee_category": "official_fee", "description": "IPOS Search & Exam Official Fee", "amount_original": 1650.0},
                                    {"fee_category": "attorney_fee", "description": "IPOS Counsel Filing Fee", "amount_original": 1100.0},
                                ],
                                "notes": "Extracted from pasted counsel email",
                                "source_quote": "SGD 2,750.00 total",
                            },
                        }
                    else:
                        response_obj = {
                            "summary_markdown": "Extracted EuroBio Patentanwaelte quotation summary (EUR 4,000.00) from PDF.",
                            "citations": [
                                {"page": 1, "quote": "Total Estimate: EUR 4,000.00", "note": "Quotation summary line"}
                            ],
                            "extracted_deadlines": [],
                            "extracted_quotation": {
                                "law_firm_name": "EuroBio Patentanwaelte",
                                "jurisdiction_code": "EPO",
                                "stage": "Regional Phase & Divisional",
                                "quote_reference": "EB-Q-2026-088-AI",
                                "quote_date": "2026-10-01",
                                "currency": "EUR",
                                "line_items": [
                                    {"fee_category": "official_fee", "description": "EPO Official Fees", "amount_original": 2500.0},
                                    {"fee_category": "attorney_fee", "description": "Divisional Attorney Fee", "amount_original": 1500.0},
                                ],
                                "notes": "Extracted from Vault PDF",
                            },
                        }
                else:
                    response_obj = {
                        "summary_markdown": (
                            "### Fictional Office Action Summary\n"
                            "- Rejects independent and dependent Claims 1–8 over prior art hydrolase disclosures.\n"
                            "- Shortened statutory period is 3 months from mail date `2026-11-20`."
                        ),
                        "citations": [
                            {
                                "page": 1,
                                "quote": "Mail Date: 2026-11-20 | Shortened Statutory Period: 3 Months",
                                "note": "USPTO response clock trigger",
                            },
                            {
                                "page": 1,
                                "quote": "Summary: Fictional rejection of Claims 1-8 over prior art hydrolase.",
                                "note": "Substantive rejection scope",
                            },
                        ],
                        "extracted_deadlines": [
                            {
                                "title": "USPTO Non-Final OA Response Due (AI Draft - Verify Mail Date)",
                                "due_date": "2027-02-20",
                                "classification": "statutory_extendable",
                                "page": 1,
                                "source_quote": "Mail Date: 2026-11-20 | Shortened Statutory Period: 3 Months",
                                "confidence_note": "Extracted from page 1; verify official mailing notice and extension rules.",
                            }
                        ],
                        "extracted_quotation": None,
                    }

                self._send_json(
                    200,
                    {
                        "id": "chatcmpl-local-mock",
                        "object": "chat.completion",
                        "model": str(body.get("model") or state.model_id),
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": json.dumps(response_obj),
                                },
                                "finish_reason": "stop",
                            }
                        ],
                    },
                )

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
