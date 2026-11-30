from __future__ import annotations

import email
import email.policy
import email.utils
import hashlib
import html
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfig, load_config, save_config
from app.core.network_guard import OutboundNetworkBlockedError, guarded_http_request, validate_outbound_url
from app.core.vault import check_vault_health
from app.models.deadlines import Deadline, DeadlineChangeLog
from app.models.documents_system import AIAnalysis, AIDraft, AuditLog, Document, DocumentChunk, DocumentLink
from app.models.parties import Attorney, LawFirm
from app.models.portfolio import Jurisdiction, PatentApplication, PatentFamily
from app.schemas.domain import DeadlineOut
from app.services.deadline_engine import normalize_reminder_days_json
from app.services.document_service import _resolve_vault_file_safe, store_vault_email_document
from app.services.financial_service import create_quotation, resolve_fx_rate

PROMPT_VERSION = "phase5-v1"
MAX_CONTEXT_CHARS = 16000

_JURISDICTION_ALIASES = {
    "US": "USPTO",
    "USA": "USPTO",
    "USPTO": "USPTO",
    "EP": "EPO",
    "EPO": "EPO",
    "EU": "EPO",
    "CA": "CIPO",
    "CIPO": "CIPO",
    "WO": "WIPO",
    "PCT": "WIPO",
    "WIPO": "WIPO",
    "SG": "IPOS",
    "IPOS": "IPOS",
    "CN": "CNIPA",
    "CNIPA": "CNIPA",
    "VN": "IPVN",
    "IPVN": "IPVN",
    "IN": "IPIN",
    "IPIN": "IPIN",
}


def _lm_endpoint(base_url: str, path_suffix: str) -> str:
    clean = (base_url or "").strip().rstrip("/")
    suffix = path_suffix if path_suffix.startswith("/") else f"/{path_suffix}"
    if clean.endswith("/v1"):
        return f"{clean}{suffix}"
    return f"{clean}/v1{suffix}"


def _doc_brief(doc: Document | None) -> dict[str, Any] | None:
    if not doc:
        return None
    return {
        "id": doc.id,
        "title": doc.title,
        "document_type": doc.document_type,
        "original_filename": doc.original_filename,
        "mime_type": doc.mime_type,
        "sha256_hash": doc.sha256_hash,
        "vault_relative_path": doc.vault_relative_path,
        "exclude_from_ai_index": doc.exclude_from_ai_index,
    }


def _parse_iso_date_safe(raw: Any) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    txt = str(raw).strip()
    if not txt:
        return None
    m = re.search(r"\d{4}-\d{2}-\d{2}", txt)
    if m:
        try:
            return date.fromisoformat(m.group(0))
        except ValueError:
            return None
    return None


def _strip_html(raw_html: str) -> str:
    no_scripts = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", no_scripts)
    text = html.unescape(text)
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def _normalize_fee_category(raw: Any) -> str:
    val = str(raw or "").strip().lower().replace(" ", "_")
    if "official" in val or "gov" in val or "pto" in val or "filing_fee" in val:
        return "official_fee"
    if "translat" in val:
        return "translation_fee"
    if "annuit" in val or "maint" in val or "renewal" in val:
        return "annuity"
    if "disburs" in val:
        return "disbursement"
    if "other" in val:
        return "other"
    return "attorney_fee"


def _normalize_jurisdiction(db: Session, raw: Any, fallback_app: PatentApplication | None = None) -> str | None:
    if raw:
        candidate = str(raw).strip().upper()
        mapped = _JURISDICTION_ALIASES.get(candidate, candidate)
        if db.get(Jurisdiction, mapped):
            return mapped
        for token in re.findall(r"[A-Z]{2,5}", candidate):
            m = _JURISDICTION_ALIASES.get(token, token)
            if db.get(Jurisdiction, m):
                return m
    if fallback_app and db.get(Jurisdiction, fallback_app.jurisdiction_code):
        return fallback_app.jurisdiction_code
    return None


def _match_law_firm_and_attorney(
    db: Session,
    firm_name: str | None,
    attorney_name: str | None,
) -> tuple[LawFirm | None, Attorney | None]:
    matched_firm: LawFirm | None = None
    matched_att: Attorney | None = None
    firms = db.execute(select(LawFirm)).scalars().all()
    attorneys = db.execute(select(Attorney)).scalars().all()

    if firm_name and firm_name.strip():
        needle = re.sub(r"\(fictional\)", "", firm_name, flags=re.IGNORECASE).strip().lower()
        for f in firms:
            fname = re.sub(r"\(fictional\)", "", f.name, flags=re.IGNORECASE).strip().lower()
            if needle and (needle == fname or needle in fname or fname in needle):
                matched_firm = f
                break
        if matched_firm is None:
            words = [w for w in re.findall(r"[a-z]{4,}", needle) if w not in ("patent", "counsel", "group", "llp", "biotech")]
            for f in firms:
                fname = f.name.lower()
                if words and any(w in fname for w in words):
                    matched_firm = f
                    break

    if attorney_name and attorney_name.strip():
        aneedle = re.sub(r"\(fictional\)", "", attorney_name, flags=re.IGNORECASE).strip().lower()
        for a in attorneys:
            aname = re.sub(r"\(fictional\)", "", a.full_name, flags=re.IGNORECASE).strip().lower()
            if aneedle and (aneedle in aname or aname in aneedle):
                matched_att = a
                if matched_firm is None:
                    matched_firm = db.get(LawFirm, a.law_firm_id)
                break
    return matched_firm, matched_att


def _resolve_linked_context(
    db: Session,
    doc_id: int,
    explicit_family_id: int | None = None,
    explicit_application_id: int | None = None,
) -> tuple[PatentFamily | None, PatentApplication | None]:
    app = db.get(PatentApplication, explicit_application_id) if explicit_application_id else None
    fam = db.get(PatentFamily, explicit_family_id) if explicit_family_id else (db.get(PatentFamily, app.family_id) if app else None)
    if app is not None or fam is not None:
        return fam, app

    links = db.execute(select(DocumentLink).where(DocumentLink.document_id == doc_id)).scalars().all()
    for l in links:
        if l.entity_type == "patent_application":
            a = db.get(PatentApplication, l.entity_id)
            if a and a.deleted_at is None:
                return db.get(PatentFamily, a.family_id), a
    for l in links:
        if l.entity_type == "patent_family":
            f = db.get(PatentFamily, l.entity_id)
            if f and f.deleted_at is None:
                first_app = (
                    db.execute(
                        select(PatentApplication)
                        .where(PatentApplication.family_id == f.id, PatentApplication.deleted_at.is_(None))
                        .order_by(PatentApplication.id.asc())
                    )
                    .scalars()
                    .first()
                )
                return f, first_app
    return None, None


def get_ai_status(db: Session) -> dict[str, Any]:
    """
    Safely check whether local LM Studio and the external Document Vault are ready.
    Never throws on connection refusal or offline drive; returns clear 'ai_unavailable' state.
    """
    cfg = load_config()
    vault = check_vault_health(db=db)
    vault_online = vault["state"] == "online"

    base_payload: dict[str, Any] = {
        "available": False,
        "state": "lm_studio_offline",
        "ai_enabled": bool(cfg.ai_enabled),
        "vault_online": vault_online,
        "vault_state": vault["state"],
        "lm_studio_url": cfg.lm_studio_url,
        "lm_studio_reachable": False,
        "available_models": [],
        "selected_model": cfg.ai_selected_model,
        "timeout_seconds": cfg.ai_timeout_seconds,
        "loopback_only": True,
        "openai_sdk_installed": False,
        "message": "",
    }

    if not cfg.ai_enabled:
        base_payload["state"] = "disabled"
        base_payload["message"] = (
            "AI unavailable: Local LM Studio integration is turned off in settings."
        )
        return base_payload

    if not vault_online:
        base_payload["state"] = "vault_offline"
        base_payload["message"] = (
            f"AI unavailable: Document Vault is offline ({vault['state'].replace('_', ' ')}). "
            "Reconnect the external drive to run local AI document analysis."
        )
        return base_payload

    try:
        resp = guarded_http_request(
            "GET",
            _lm_endpoint(cfg.lm_studio_url, "/models"),
            purpose="lm_studio_health_check",
            channel="local_lm_studio",
            lm_studio_url=cfg.lm_studio_url,
            timeout=2.0,
        )
    except OutboundNetworkBlockedError as exc:
        base_payload["state"] = "invalid_config"
        base_payload["message"] = f"AI unavailable: {exc}"
        return base_payload
    except httpx.TimeoutException:
        base_payload["state"] = "lm_studio_timeout"
        base_payload["message"] = (
            f"Local LM Studio health check timed out after 2.0s at {cfg.lm_studio_url}. "
            "Verify whether LM Studio is busy loading a large model."
        )
        return base_payload
    except httpx.HTTPError:
        base_payload["state"] = "lm_studio_offline"
        base_payload["message"] = (
            f"AI unavailable: Local LM Studio is not running or unreachable at {cfg.lm_studio_url}. "
            "Start LM Studio Server on 127.0.0.1 to analyze documents locally."
        )
        return base_payload

    if resp.status_code != 200:
        base_payload["state"] = "lm_studio_offline"
        base_payload["message"] = (
            f"AI unavailable: Local LM Studio responded with HTTP {resp.status_code}."
        )
        return base_payload

    try:
        body = resp.json()
        raw_models = body.get("data", []) if isinstance(body, dict) else []
        models = [str(m["id"]) for m in raw_models if isinstance(m, dict) and m.get("id")]
    except ValueError:
        base_payload["state"] = "lm_studio_offline"
        base_payload["message"] = "AI unavailable: Unexpected non-JSON response from LM Studio /v1/models."
        return base_payload

    base_payload["lm_studio_reachable"] = True
    base_payload["available_models"] = models
    if not models:
        base_payload["state"] = "no_model_loaded"
        base_payload["message"] = (
            "AI unavailable: LM Studio is running on loopback, but no local model is loaded yet."
        )
        return base_payload

    selected = cfg.ai_selected_model if cfg.ai_selected_model in models else models[0]
    base_payload["available"] = True
    base_payload["state"] = "online"
    base_payload["selected_model"] = selected
    base_payload["message"] = (
        f"Local LM Studio ready ({selected}) at {cfg.lm_studio_url}. Zero cloud AI calls."
    )
    return base_payload


def update_ai_settings(db: Session, updates: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    if "lm_studio_url" in updates and updates["lm_studio_url"] is not None:
        raw_url = updates["lm_studio_url"].strip().rstrip("/")
        try:
            validate_outbound_url(
                _lm_endpoint(raw_url, "/models"),
                purpose="validate_lm_studio_url",
                channel="local_lm_studio",
                lm_studio_url=raw_url,
            )
        except OutboundNetworkBlockedError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        cfg.lm_studio_url = raw_url
    if "ai_enabled" in updates and updates["ai_enabled"] is not None:
        cfg.ai_enabled = bool(updates["ai_enabled"])
    if "ai_selected_model" in updates:
        cfg.ai_selected_model = (updates["ai_selected_model"] or "").strip() or None
    if "ai_timeout_seconds" in updates and updates["ai_timeout_seconds"] is not None:
        cfg.ai_timeout_seconds = float(updates["ai_timeout_seconds"])

    save_config(cfg)
    db.add(
        AuditLog(
            action="ai_settings_updated",
            entity_type="ai_settings",
            entity_id="local_lm_studio",
            detail_json=json.dumps(
                {
                    "ai_enabled": cfg.ai_enabled,
                    "lm_studio_url": cfg.lm_studio_url,
                    "ai_selected_model": cfg.ai_selected_model,
                }
            ),
        )
    )
    db.commit()
    return get_ai_status(db)


def _call_lm_studio_chat(
    cfg: AppConfig,
    *,
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    purpose: str,
) -> tuple[str, str]:
    endpoint = _lm_endpoint(cfg.lm_studio_url, "/chat/completions")
    payload = {
        "model": model_name,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    try:
        resp = guarded_http_request(
            "POST",
            endpoint,
            purpose=purpose,
            channel="local_lm_studio",
            lm_studio_url=cfg.lm_studio_url,
            timeout=cfg.ai_timeout_seconds,
            json=payload,
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504,
            detail={
                "code": "ai_timeout",
                "state": "lm_studio_timeout",
                "message": (
                    f"Local LM Studio request timed out after {cfg.ai_timeout_seconds:g}s ({exc}). "
                    "No partial changes were saved."
                ),
            },
        ) from exc
    except (httpx.HTTPError, OutboundNetworkBlockedError) as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": "lm_studio_offline",
                "message": f"AI unavailable during request: {exc}. No partial changes were saved.",
            },
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": "lm_studio_error",
                "message": f"AI unavailable: Local LM Studio returned HTTP {resp.status_code}. No partial changes were saved.",
            },
        )

    try:
        data = resp.json()
        choices = data.get("choices") or []
        message_obj = choices[0]["message"]
        content = str(message_obj.get("content") or "")
        used_model = str(data.get("model") or model_name)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": "lm_studio_error",
                "message": f"AI unavailable: Unexpected LM Studio chat response format ({exc}).",
            },
        ) from exc

    if not content.strip():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": "lm_studio_error",
                "message": "AI unavailable: LM Studio returned an empty completion.",
            },
        )
    return content, used_model


def _parse_ai_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    parsed: dict[str, Any] | None = None
    try:
        candidate = json.loads(cleaned)
        if isinstance(candidate, dict):
            parsed = candidate
    except ValueError:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            try:
                candidate = json.loads(cleaned[first_brace : last_brace + 1])
                if isinstance(candidate, dict):
                    parsed = candidate
            except ValueError:
                parsed = None

    if parsed is None:
        return {
            "parse_ok": False,
            "extraction_status": "extraction_failed",
            "summary_markdown": raw_text.strip(),
            "citations": [],
            "extracted_deadlines": [],
            "extracted_quotation": None,
        }

    citations = parsed.get("citations") if isinstance(parsed.get("citations"), list) else []
    deadlines = parsed.get("extracted_deadlines") if isinstance(parsed.get("extracted_deadlines"), list) else []
    quotation = parsed.get("extracted_quotation") if isinstance(parsed.get("extracted_quotation"), dict) else None
    summary = str(parsed.get("summary_markdown") or parsed.get("summary") or raw_text.strip())
    return {
        "parse_ok": True,
        "extraction_status": "completed",
        "summary_markdown": summary,
        "citations": citations,
        "extracted_deadlines": deadlines,
        "extracted_quotation": quotation,
    }


def _pack_analysis_meta(
    *,
    citations: list[Any],
    extraction_status: str,
    coverage: dict[str, Any] | None,
    warnings: list[str],
    pdf_attachments: list[str],
) -> str:
    return json.dumps(
        {
            "citations": citations,
            "extraction_status": extraction_status,
            "coverage": coverage,
            "warnings": warnings,
            "pdf_attachments": pdf_attachments,
        }
    )


def _unpack_analysis_meta(raw: str | None) -> dict[str, Any]:
    empty = {
        "citations": [],
        "extraction_status": "completed",
        "coverage": None,
        "warnings": [],
        "pdf_attachments": [],
    }
    if not raw:
        return empty
    try:
        loaded = json.loads(raw)
    except ValueError:
        return empty
    if isinstance(loaded, list):
        return {**empty, "citations": loaded}
    if isinstance(loaded, dict):
        return {
            "citations": loaded.get("citations") if isinstance(loaded.get("citations"), list) else [],
            "extraction_status": str(loaded.get("extraction_status") or "completed"),
            "coverage": loaded.get("coverage") if isinstance(loaded.get("coverage"), dict) else None,
            "warnings": loaded.get("warnings") if isinstance(loaded.get("warnings"), list) else [],
            "pdf_attachments": loaded.get("pdf_attachments") if isinstance(loaded.get("pdf_attachments"), list) else [],
        }
    return empty


def _build_text_coverage(
    segments: list[tuple[int, int, str]],
    *,
    total_pages: int,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> tuple[str, dict[str, Any]]:
    non_empty = [(p1, p2, txt) for (p1, p2, txt) in segments if txt]
    if not non_empty:
        return "", {
            "analyzed_chars": 0,
            "total_chars": 0,
            "truncated": False,
            "analyzed_page_start": 1,
            "analyzed_page_end": total_pages,
            "total_pages": total_pages,
            "summary": f"Analyzed 0 characters (pages 1–{total_pages}).",
        }

    full_text = "\n\n".join(txt for _p1, _p2, txt in non_empty)
    total_chars = len(full_text)
    if total_chars <= max_chars:
        p_start = min(p1 for p1, _p2, _t in non_empty)
        p_end = max(total_pages, max(p2 for _p1, p2, _t in non_empty))
        return full_text, {
            "analyzed_chars": total_chars,
            "total_chars": total_chars,
            "truncated": False,
            "analyzed_page_start": p_start,
            "analyzed_page_end": p_end,
            "total_pages": p_end,
            "summary": f"Analyzed all {total_chars:,} of {total_chars:,} characters (pages {p_start}–{p_end} of {p_end}).",
        }

    included_parts: list[str] = []
    used_chars = 0
    a_start: int | None = None
    a_end = 1
    for p1, p2, txt in non_empty:
        sep = "\n\n" if included_parts else ""
        remaining = max_chars - used_chars - len(sep)
        if remaining <= 0:
            break
        if a_start is None:
            a_start = p1
        if len(txt) <= remaining:
            included_parts.append(sep + txt)
            used_chars += len(sep) + len(txt)
            a_end = max(a_end, p2)
        else:
            included_parts.append(sep + txt[:remaining])
            used_chars += len(sep) + remaining
            a_end = max(a_end, p1)
            break

    context_text = "".join(included_parts)
    start_p = a_start or 1
    end_p = max(start_p, a_end)
    eff_total_pages = max(total_pages, end_p, max(p2 for _p1, p2, _t in non_empty))
    return context_text, {
        "analyzed_chars": len(context_text),
        "total_chars": total_chars,
        "truncated": True,
        "analyzed_page_start": start_p,
        "analyzed_page_end": end_p,
        "total_pages": eff_total_pages,
        "summary": (
            f"Analyzed first {len(context_text):,} of {total_chars:,} characters "
            f"(pages {start_p}–{end_p} of {eff_total_pages})."
        ),
    }


def _enrich_quotation_draft_payload(
    db: Session,
    raw_q: dict[str, Any],
    *,
    default_family: PatentFamily | None,
    default_app: PatentApplication | None,
    fallback_date: date | None,
) -> dict[str, Any]:
    firm_name = raw_q.get("law_firm_name") or raw_q.get("firm_name")
    attorney_name = raw_q.get("attorney_name")
    matched_firm, matched_att = _match_law_firm_and_attorney(db, firm_name, attorney_name)

    jurisdiction_code = _normalize_jurisdiction(db, raw_q.get("jurisdiction_code"), fallback_app=default_app)
    currency = (
        str(raw_q.get("currency") or (matched_firm.default_currency if matched_firm else "USD"))
        .strip()
        .upper()[:10]
    )
    if len(currency) < 3:
        currency = "USD"

    parsed_qdate = _parse_iso_date_safe(raw_q.get("quote_date")) or fallback_date or date.today()
    parsed_valid_until = _parse_iso_date_safe(raw_q.get("valid_until"))

    raw_items = raw_q.get("line_items") if isinstance(raw_q.get("line_items"), list) else []
    clean_items: list[dict[str, Any]] = []
    total_orig = Decimal("0")
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        try:
            amt = Decimal(str(item.get("amount_original", 0)))
            if amt < 0:
                amt = Decimal("0")
        except (InvalidOperation, ValueError):
            amt = Decimal("0")
        total_orig += amt
        clean_items.append(
            {
                "application_id": item.get("application_id") or (default_app.id if default_app else None),
                "fee_category": _normalize_fee_category(item.get("fee_category")),
                "description": str(item.get("description") or "Quoted service").strip()[:240],
                "amount_original": float(amt.quantize(Decimal("0.01"))),
                "is_estimate": True,
            }
        )

    if not clean_items:
        try:
            fallback_amt = Decimal(str(raw_q.get("total_original") or 0))
            if fallback_amt < 0:
                fallback_amt = Decimal("0")
        except (InvalidOperation, ValueError):
            fallback_amt = Decimal("0")
        total_orig = fallback_amt
        clean_items.append(
            {
                "application_id": default_app.id if default_app else None,
                "fee_category": "attorney_fee",
                "description": str(raw_q.get("stage") or "Quoted patent services").strip()[:240],
                "amount_original": float(fallback_amt.quantize(Decimal("0.01"))),
                "is_estimate": True,
            }
        )

    fx_preview: float | None = None
    fx_date_preview: str | None = None
    est_usd_preview: float | None = None
    try:
        rate, rdate = resolve_fx_rate(db, currency, parsed_qdate, None, None)
        fx_preview = float(rate)
        fx_date_preview = rdate.isoformat()
        est_usd_preview = float((total_orig * rate).quantize(Decimal("0.01")))
    except HTTPException:
        pass

    return {
        "verification_status": "provisional",
        "unverified": True,
        "requires_manual_verification": True,
        "law_firm_name": firm_name,
        "suggested_law_firm_id": matched_firm.id if matched_firm else None,
        "suggested_law_firm_name": matched_firm.name if matched_firm else None,
        "attorney_name": attorney_name,
        "suggested_attorney_id": matched_att.id if matched_att else None,
        "suggested_family_id": default_family.id if default_family else None,
        "suggested_family_ref": default_family.internal_ref if default_family else None,
        "suggested_application_id": default_app.id if default_app else None,
        "suggested_application_number": default_app.application_number if default_app else None,
        "jurisdiction_code": jurisdiction_code or "USPTO",
        "stage": str(raw_q.get("stage") or "Prosecution").strip()[:80],
        "quote_reference": str(raw_q.get("quote_reference")).strip()[:80] if raw_q.get("quote_reference") else None,
        "quote_date": parsed_qdate.isoformat(),
        "valid_until": parsed_valid_until.isoformat() if parsed_valid_until else None,
        "currency": currency,
        "fx_rate_to_usd_preview": fx_preview,
        "fx_rate_date_preview": fx_date_preview,
        "total_original": float(total_orig.quantize(Decimal("0.01"))),
        "estimated_total_usd": est_usd_preview,
        "line_items": clean_items,
        "notes": raw_q.get("notes"),
        "source_quote": raw_q.get("source_quote"),
    }


def _enrich_deadline_draft_payload(
    raw_dl: dict[str, Any],
    *,
    default_family: PatentFamily | None,
    default_app: PatentApplication | None,
    coverage_summary: str | None = None,
) -> dict[str, Any]:
    raw_cls = str(raw_dl.get("classification") or "statutory_extendable").strip()
    if raw_cls not in ("statutory_non_extendable", "statutory_extendable", "annuity", "internal_reminder"):
        raw_cls = "statutory_extendable"
    raw_due = raw_dl.get("due_date")
    parsed_due = _parse_iso_date_safe(raw_due)
    raw_due_text = str(raw_due).strip() if raw_due not in (None, "") else None
    return {
        "source_type": "ai_extracted",
        "verification_status": "provisional",
        "unverified": True,
        "requires_manual_verification": True,
        "suggested_family_id": default_family.id if default_family else None,
        "suggested_family_ref": default_family.internal_ref if default_family else None,
        "suggested_application_id": default_app.id if default_app else None,
        "suggested_application_number": default_app.application_number if default_app else None,
        "title": str(raw_dl.get("title") or "AI-Extracted Deadline Draft").strip()[:240],
        "due_date": parsed_due.isoformat() if parsed_due else None,
        "raw_due_date_text": raw_due_text,
        "classification": raw_cls,
        "page": raw_dl.get("page"),
        "source_quote": raw_dl.get("source_quote"),
        "confidence_note": raw_dl.get("confidence_note") or "Provisional AI extraction — verify against official source.",
        "coverage_summary": coverage_summary,
    }


def _system_prompt_for_analysis(analysis_type: str) -> str:
    base_rules = (
        "You are a local patent portfolio assistant operating offline. "
        "Analyze ONLY the provided document text. Never fabricate citations, dates, amounts, or legal advice. "
        "Respond with a SINGLE valid JSON object containing exact keys:\n"
        '{\n'
        '  "summary_markdown": string,\n'
        '  "citations": [{"page": integer, "quote": string, "note": string}],\n'
        '  "extracted_deadlines": [{"title": string, "due_date": "YYYY-MM-DD", '
        '"classification": "statutory_non_extendable"|"statutory_extendable"|"annuity"|"internal_reminder", '
        '"page": integer, "source_quote": string, "confidence_note": string}],\n'
        '  "extracted_quotation": null or {"law_firm_name": string|null, "attorney_name": string|null, '
        '"jurisdiction_code": string|null, "stage": string|null, "quote_reference": string|null, '
        '"quote_date": "YYYY-MM-DD"|null, "valid_until": "YYYY-MM-DD"|null, "currency": string, '
        '"line_items": [{"fee_category": "attorney_fee"|"official_fee"|"translation_fee"|"annuity"|"other", '
        '"description": string, "amount_original": number}], "notes": string|null, "source_quote": string|null}\n'
        "}\n"
    )
    if analysis_type == "extract_quotation":
        return base_rules + "Focus on extracting fee quotation line items, currency, firm, jurisdiction, and validity date accurately."
    if analysis_type == "extract_deadlines":
        return base_rules + "Focus on identifying action due dates and statutory/procedural response periods with exact quotes."
    if analysis_type == "office_action_review":
        return base_rules + "Summarize rejections, prior art references, cited claims, response deadlines, and cite exact pages."
    return base_rules + "Summarize key biotech patent facts, citations, any deadlines, and any fee quotations."


def _serialize_draft(
    db: Session,
    draft: AIDraft,
    analysis: AIAnalysis | None,
    doc: Document | None,
) -> dict[str, Any]:
    payload = json.loads(draft.proposed_payload_json)
    meta = _unpack_analysis_meta(analysis.citations_json if analysis else None)

    live_deadline_status: str | None = None
    if draft.target_entity_type == "deadline" and draft.committed_record_id is not None:
        dl = db.get(Deadline, draft.committed_record_id)
        if dl:
            live_deadline_status = dl.verification_status

    return {
        "id": draft.id,
        "analysis_id": draft.analysis_id,
        "document_id": analysis.document_id if analysis else None,
        "source_document": _doc_brief(doc),
        "analysis_type": analysis.analysis_type if analysis else None,
        "model_name": analysis.model_name if analysis else None,
        "extraction_status": meta["extraction_status"],
        "coverage": meta["coverage"],
        "analysis_warnings": meta["warnings"],
        "pdf_attachments": meta["pdf_attachments"],
        "target_entity_type": draft.target_entity_type,
        "proposed_payload": payload,
        "citations": meta["citations"],
        "review_status": draft.review_status,
        "committed_record_id": draft.committed_record_id,
        "committed_deadline_verification_status": live_deadline_status,
        "reviewed_at": draft.reviewed_at.isoformat() if draft.reviewed_at else None,
        "created_at": draft.created_at.isoformat() if draft.created_at else None,
    }


def _serialize_analysis(db: Session, analysis: AIAnalysis, doc: Document | None, drafts: list[AIDraft]) -> dict[str, Any]:
    meta = _unpack_analysis_meta(analysis.citations_json)
    return {
        "id": analysis.id,
        "document_id": analysis.document_id,
        "source_document": _doc_brief(doc),
        "analysis_type": analysis.analysis_type,
        "model_name": analysis.model_name,
        "prompt_version": analysis.prompt_version,
        "extraction_status": meta["extraction_status"],
        "coverage": meta["coverage"],
        "warnings": meta["warnings"],
        "pdf_attachments": meta["pdf_attachments"],
        "output_markdown": analysis.output_markdown,
        "citations": meta["citations"],
        "drafts": [_serialize_draft(db, d, analysis, doc) for d in drafts],
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
    }


def _persist_analysis_and_drafts(
    db: Session,
    *,
    doc: Document,
    analysis_type: str,
    model_name: str,
    parsed: dict[str, Any],
    default_family: PatentFamily | None,
    default_app: PatentApplication | None,
    fallback_date: date | None,
    audit_action: str,
    coverage: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
    pdf_attachments: list[str] | None = None,
) -> tuple[AIAnalysis, list[AIDraft]]:
    merged_warnings = list(warnings or [])
    extraction_status = str(parsed.get("extraction_status") or "completed")
    if extraction_status == "extraction_failed":
        merged_warnings.append(
            "Model reply was not valid structured JSON (extraction_failed). No deadlines or quotations could be extracted automatically."
        )

    cov_summary = coverage.get("summary") if (coverage and coverage.get("truncated")) else None
    meta_json = _pack_analysis_meta(
        citations=parsed["citations"],
        extraction_status=extraction_status,
        coverage=coverage,
        warnings=merged_warnings,
        pdf_attachments=list(pdf_attachments or []),
    )
    analysis = AIAnalysis(
        document_id=doc.id,
        analysis_type=analysis_type,
        model_name=model_name,
        prompt_version=PROMPT_VERSION,
        output_markdown=parsed["summary_markdown"],
        citations_json=meta_json,
    )
    db.add(analysis)
    db.flush()

    created_drafts: list[AIDraft] = []
    if extraction_status == "completed":
        extracted_q = parsed.get("extracted_quotation")
        if isinstance(extracted_q, dict):
            q_payload = _enrich_quotation_draft_payload(
                db,
                extracted_q,
                default_family=default_family,
                default_app=default_app,
                fallback_date=fallback_date,
            )
            if cov_summary:
                q_payload["coverage_summary"] = cov_summary
            qd = AIDraft(
                analysis_id=analysis.id,
                target_entity_type="quotation",
                proposed_payload_json=json.dumps(q_payload),
                review_status="pending_review",
            )
            db.add(qd)
            created_drafts.append(qd)

        for raw_dl in parsed.get("extracted_deadlines") or []:
            if not isinstance(raw_dl, dict):
                continue
            dl_payload = _enrich_deadline_draft_payload(
                raw_dl,
                default_family=default_family,
                default_app=default_app,
                coverage_summary=cov_summary,
            )
            dd = AIDraft(
                analysis_id=analysis.id,
                target_entity_type="deadline",
                proposed_payload_json=json.dumps(dl_payload),
                review_status="pending_review",
            )
            db.add(dd)
            created_drafts.append(dd)

    db.flush()
    db.add(
        AuditLog(
            action=audit_action,
            entity_type="ai_analysis",
            entity_id=str(analysis.id),
            detail_json=json.dumps(
                {
                    "document_id": doc.id,
                    "analysis_type": analysis_type,
                    "model_name": model_name,
                    "extraction_status": extraction_status,
                    "truncated": bool(coverage and coverage.get("truncated")),
                    "pdf_attachments": list(pdf_attachments or []),
                    "draft_count": len(created_drafts),
                    "all_drafts_provisional": True,
                }
            ),
        )
    )
    return analysis, created_drafts


def analyze_document(
    db: Session,
    *,
    document_id: int,
    analysis_type: str = "general_summary",
    custom_prompt: str | None = None,
    model_override: str | None = None,
    family_id: int | None = None,
    application_id: int | None = None,
) -> dict[str, Any]:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document {document_id} not found.")
    if doc.exclude_from_ai_index:
        raise HTTPException(
            status_code=403,
            detail="This document is flagged 'Exclude from AI Index' and cannot be sent to LM Studio.",
        )

    status = get_ai_status(db)
    if not status["available"]:
        if status["state"] == "lm_studio_timeout":
            raise HTTPException(
                status_code=504,
                detail={
                    "code": "ai_timeout",
                    "state": status["state"],
                    "message": status["message"],
                },
            )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": status["state"],
                "message": status["message"],
            },
        )

    cfg = load_config()
    vault_file = _resolve_vault_file_safe(cfg.vault_path, doc.vault_relative_path)
    if not vault_file.exists():
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": "vault_file_missing",
                "message": f"AI unavailable: Document file '{doc.vault_relative_path}' is missing on disk.",
            },
        )

    chunks = (
        db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
        .scalars()
        .all()
    )
    if chunks:
        segments = [
            (
                ch.page_start or 1,
                ch.page_end or ch.page_start or 1,
                f"[Page {ch.page_start or 1}-{ch.page_end or ch.page_start or 1}]\n{ch.chunk_text}",
            )
            for ch in chunks
        ]
    else:
        segments = [(1, doc.page_count or 1, doc.extracted_text or "")]

    context_text, coverage = _build_text_coverage(
        segments,
        total_pages=doc.page_count or 1,
        max_chars=MAX_CONTEXT_CHARS,
    )
    if not context_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Document has no extracted text yet. Run OCR / text extraction before AI analysis.",
        )

    default_family, default_app = _resolve_linked_context(
        db, doc.id, explicit_family_id=family_id, explicit_application_id=application_id
    )
    model_name = (model_override or "").strip() or status["selected_model"]
    system_prompt = _system_prompt_for_analysis(analysis_type)
    user_prompt = (
        f"Document Title: {doc.title}\n"
        f"Document Type: {doc.document_type}\n"
        f"Original Filename: {doc.original_filename}\n"
        f"Family: {default_family.internal_ref if default_family else 'Unlinked'}\n"
        f"Application: {default_app.application_number if default_app else 'Unlinked'}\n"
        f"Coverage: {coverage['summary']}\n"
        f"Custom Instructions: {custom_prompt or 'None'}\n\n"
        f"--- DOCUMENT CONTENT ---\n{context_text}"
    )

    # Call local LM Studio BEFORE writing any DB records so failures leave zero partial state.
    raw_reply, used_model = _call_lm_studio_chat(
        cfg,
        model_name=model_name,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        purpose=f"analyze_document_{document_id}",
    )
    parsed = _parse_ai_json_response(raw_reply)
    warnings: list[str] = []
    if coverage["truncated"]:
        warnings.append(
            f"Long document truncated for context window: {coverage['summary']}"
        )

    analysis, drafts = _persist_analysis_and_drafts(
        db,
        doc=doc,
        analysis_type=analysis_type,
        model_name=used_model,
        parsed=parsed,
        default_family=default_family,
        default_app=default_app,
        fallback_date=doc.document_date,
        audit_action="ai_document_analyzed",
        coverage=coverage,
        warnings=warnings,
    )
    db.commit()
    return _serialize_analysis(db, analysis, doc, drafts)


def _extract_email_components(
    *,
    raw_email_bytes: bytes | None,
    filename: str | None,
    pasted_text: str | None,
    subject: str | None,
    sender: str | None,
    email_date: date | None,
) -> tuple[bytes, str, str, str, str | None, date | None, str, list[str]]:
    if raw_email_bytes is not None:
        if not raw_email_bytes.strip():
            raise HTTPException(status_code=400, detail="Uploaded email file is empty.")
        msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(raw_email_bytes)
        parsed_subject = subject or str(msg.get("Subject") or "").strip() or (filename or "Quotation Email")
        parsed_sender = sender or str(msg.get("From") or "").strip() or None
        parsed_date = email_date
        if parsed_date is None and msg.get("Date"):
            try:
                parsed_date = email.utils.parsedate_to_datetime(str(msg.get("Date"))).date()
            except Exception:
                parsed_date = None

        plain_parts: list[str] = []
        html_parts: list[str] = []
        attachments: list[str] = []
        pdf_attachments: list[str] = []
        if msg.is_multipart():
            for part in msg.walk():
                disp = part.get_content_disposition()
                ctype = part.get_content_type()
                att_name = part.get_filename()
                is_pdf = ctype == "application/pdf" or (bool(att_name) and att_name.lower().endswith(".pdf"))
                if is_pdf:
                    pdf_name = att_name or "attachment.pdf"
                    if pdf_name not in pdf_attachments:
                        pdf_attachments.append(pdf_name)
                    if pdf_name not in attachments:
                        attachments.append(pdf_name)
                    continue
                if disp == "attachment":
                    attachments.append(att_name or "attachment")
                    continue
                if ctype == "text/plain":
                    plain_parts.append(part.get_content())
                elif ctype == "text/html":
                    html_parts.append(_strip_html(str(part.get_content())))
        else:
            ctype = msg.get_content_type()
            content = msg.get_content()
            if ctype == "text/html":
                html_parts.append(_strip_html(str(content)))
            else:
                plain_parts.append(str(content))

        body = "\n\n".join(p.strip() for p in (plain_parts or html_parts) if str(p).strip()).strip()
        if not body and pdf_attachments:
            body = f"Email contains attached PDF quotation file(s): {', '.join(pdf_attachments)}."
        elif not body:
            raise HTTPException(status_code=400, detail="Email contains no readable text content.")

        header_lines = [
            f"Subject: {parsed_subject}",
            f"From: {parsed_sender or 'Unknown'}",
            f"Date: {parsed_date.isoformat() if parsed_date else 'Unknown'}",
        ]
        if attachments:
            header_lines.append(f"Attachments mentioned: {', '.join(attachments)}")
        full_text = "\n".join(header_lines) + "\n\n" + body
        return (
            raw_email_bytes,
            filename or "attorney_quotation.eml",
            "message/rfc822",
            parsed_subject,
            parsed_sender,
            parsed_date,
            full_text,
            pdf_attachments,
        )

    body = (pasted_text or "").strip()
    if not body:
        raise HTTPException(status_code=400, detail="Provide either an uploaded .eml file or pasted email text.")
    parsed_subject = (subject or "").strip() or "Pasted Attorney Quotation Email"
    parsed_sender = (sender or "").strip() or None
    header_lines = [
        f"Subject: {parsed_subject}",
        f"From: {parsed_sender or 'Unspecified'}",
        f"Date: {email_date.isoformat() if email_date else date.today().isoformat()}",
    ]
    full_text = "\n".join(header_lines) + "\n\n" + body
    raw_bytes = full_text.encode("utf-8")
    return (
        raw_bytes,
        filename or "pasted_quotation_email.txt",
        "text/plain",
        parsed_subject,
        parsed_sender,
        email_date,
        full_text,
        [],
    )


def extract_quotation_from_email(
    db: Session,
    *,
    raw_email_bytes: bytes | None = None,
    filename: str | None = None,
    pasted_text: str | None = None,
    subject: str | None = None,
    sender: str | None = None,
    email_date: date | None = None,
    family_id: int | None = None,
    application_id: int | None = None,
    model_override: str | None = None,
) -> dict[str, Any]:
    # Preflight BEFORE reading/writing Vault or DB
    status = get_ai_status(db)
    if not status["available"]:
        if status["state"] == "lm_studio_timeout":
            raise HTTPException(
                status_code=504,
                detail={
                    "code": "ai_timeout",
                    "state": status["state"],
                    "message": status["message"],
                },
            )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "ai_unavailable",
                "state": status["state"],
                "message": status["message"],
            },
        )

    if family_id is not None:
        fam = db.get(PatentFamily, family_id)
        if not fam or fam.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Patent family {family_id} not found.")
    if application_id is not None:
        app = db.get(PatentApplication, application_id)
        if not app or app.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Patent application {application_id} not found.")
        if family_id is None:
            family_id = app.family_id

    (
        archive_bytes,
        archive_name,
        mime_type,
        parsed_subject,
        parsed_sender,
        parsed_date,
        full_text,
        pdf_attachments,
    ) = _extract_email_components(
        raw_email_bytes=raw_email_bytes,
        filename=filename,
        pasted_text=pasted_text,
        subject=subject,
        sender=sender,
        email_date=email_date,
    )

    context_text, coverage = _build_text_coverage(
        [(1, 1, full_text)],
        total_pages=1,
        max_chars=MAX_CONTEXT_CHARS,
    )
    cfg = load_config()
    model_name = (model_override or "").strip() or status["selected_model"]
    system_prompt = _system_prompt_for_analysis("extract_quotation")
    user_prompt = (
        f"Extract all quotation amounts, currency, line items, law firm, attorney, jurisdiction, stage, "
        f"validity date, and any referenced deadlines from this email correspondence.\n\n"
        f"--- EMAIL CONTENT ---\n{context_text}"
    )

    # Call LM Studio FIRST so failed/timed-out/offline LM Studio leaves ZERO Vault files & ZERO DB rows!
    raw_reply, used_model = _call_lm_studio_chat(
        cfg,
        model_name=model_name,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        purpose="extract_quotation_email",
    )
    parsed = _parse_ai_json_response(raw_reply)
    warnings: list[str] = []
    if coverage["truncated"]:
        warnings.append(f"Long email truncated for context window: {coverage['summary']}")
    if pdf_attachments:
        warnings.append(
            f"PDF attachment(s) detected in email: {', '.join(pdf_attachments)}. "
            "Upload the PDF file(s) to the Document Vault and run 'Extract Quotation → Existing Vault PDF' to extract their fees."
        )
    if parsed["extraction_status"] == "completed" and parsed.get("extracted_quotation") is None:
        warnings.append(
            "Model reply succeeded but did not identify structured quotation amounts inside the email text."
        )

    created_path: Path | None = None
    try:
        doc, created_path = store_vault_email_document(
            db,
            raw_bytes=archive_bytes,
            filename=archive_name,
            title=parsed_subject,
            extracted_text=full_text,
            mime_type=mime_type,
            document_date=parsed_date or date.today(),
            notes=f"Imported for local LM Studio quotation extraction (Sender: {parsed_sender or 'Unspecified'}).",
            family_ids=[family_id] if family_id else [],
            application_ids=[application_id] if application_id else [],
        )
        default_family, default_app = _resolve_linked_context(
            db, doc.id, explicit_family_id=family_id, explicit_application_id=application_id
        )
        analysis, drafts = _persist_analysis_and_drafts(
            db,
            doc=doc,
            analysis_type="email_quotation_extraction",
            model_name=used_model,
            parsed=parsed,
            default_family=default_family,
            default_app=default_app,
            fallback_date=parsed_date or date.today(),
            audit_action="ai_email_quotation_extracted",
            coverage=coverage,
            warnings=warnings,
            pdf_attachments=pdf_attachments,
        )
        db.commit()
        return _serialize_analysis(db, analysis, doc, drafts)
    except Exception:
        db.rollback()
        if created_path is not None:
            created_path.unlink(missing_ok=True)
        raise


def list_analyses(db: Session, document_id: int | None = None) -> list[dict[str, Any]]:
    stmt = select(AIAnalysis).order_by(AIAnalysis.created_at.desc(), AIAnalysis.id.desc())
    if document_id is not None:
        stmt = stmt.where(AIAnalysis.document_id == document_id)
    analyses = db.execute(stmt).scalars().all()
    if not analyses:
        return []
    doc_ids = {a.document_id for a in analyses}
    docs_map = {d.id: d for d in db.execute(select(Document).where(Document.id.in_(doc_ids))).scalars().all()}
    a_ids = [a.id for a in analyses]
    all_drafts = (
        db.execute(select(AIDraft).where(AIDraft.analysis_id.in_(a_ids)).order_by(AIDraft.id.asc()))
        .scalars()
        .all()
    )
    drafts_by_a: dict[int, list[AIDraft]] = {}
    for dr in all_drafts:
        drafts_by_a.setdefault(dr.analysis_id, []).append(dr)

    return [_serialize_analysis(db, a, docs_map.get(a.document_id), drafts_by_a.get(a.id, [])) for a in analyses]


def list_ai_drafts(
    db: Session,
    *,
    review_status: str | None = None,
    target_entity_type: str | None = None,
    document_id: int | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(AIDraft, AIAnalysis, Document)
        .join(AIAnalysis, AIDraft.analysis_id == AIAnalysis.id)
        .join(Document, AIAnalysis.document_id == Document.id)
        .order_by(AIDraft.created_at.desc(), AIDraft.id.desc())
    )
    if review_status:
        stmt = stmt.where(AIDraft.review_status == review_status)
    if target_entity_type:
        stmt = stmt.where(AIDraft.target_entity_type == target_entity_type)
    if document_id is not None:
        stmt = stmt.where(AIAnalysis.document_id == document_id)
    rows = db.execute(stmt).all()
    return [_serialize_draft(db, dr, an, doc) for dr, an, doc in rows]


def verify_ai_draft(
    db: Session,
    draft_id: int,
    overrides: dict[str, Any] | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    draft = db.get(AIDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail=f"AI draft {draft_id} not found.")
    if draft.review_status != "pending_review":
        raise HTTPException(
            status_code=400,
            detail=f"AI draft #{draft_id} is already '{draft.review_status}' and cannot be re-committed.",
        )

    analysis = db.get(AIAnalysis, draft.analysis_id)
    doc = db.get(Document, analysis.document_id) if analysis else None
    proposed = json.loads(draft.proposed_payload_json)
    merged = {**proposed, **(overrides or {})}
    now = datetime.now(timezone.utc)

    if draft.target_entity_type == "quotation":
        law_firm_id = merged.get("law_firm_id") or merged.get("suggested_law_firm_id")
        if not law_firm_id:
            raise HTTPException(
                status_code=400,
                detail="Select a Law Firm before verifying and committing this quotation draft.",
            )
        jurisdiction_code = (merged.get("jurisdiction_code") or "").strip().upper()
        if not jurisdiction_code:
            raise HTTPException(status_code=400, detail="Jurisdiction code is required to commit quotation.")
        raw_qdate = merged.get("quote_date")
        qdate = _parse_iso_date_safe(raw_qdate) or date.today()
        valid_until = _parse_iso_date_safe(merged.get("valid_until"))
        fx_rate_raw = merged.get("fx_rate_to_usd")
        fx_rate = Decimal(str(fx_rate_raw)) if fx_rate_raw not in (None, "", 0) else None
        fx_date = _parse_iso_date_safe(merged.get("fx_rate_date"))

        line_items = merged.get("line_items") or []
        if not isinstance(line_items, list) or not line_items:
            raise HTTPException(status_code=400, detail="At least one quotation line item is required.")

        norm_items = []
        default_app_id = merged.get("application_id") or merged.get("suggested_application_id")
        for li in line_items:
            norm_items.append(
                {
                    "application_id": li.get("application_id") or default_app_id,
                    "fee_category": _normalize_fee_category(li.get("fee_category")),
                    "description": str(li.get("description") or "Quoted service").strip()[:240],
                    "amount_original": Decimal(str(li.get("amount_original", 0))),
                    "is_estimate": bool(li.get("is_estimate", True)),
                }
            )

        status_val = str(merged.get("status") or "received").strip()
        if status_val not in ("received", "under_review", "selected", "declined", "expired"):
            status_val = "received"

        combined_notes = notes or merged.get("notes") or ""
        prov_tag = f"Verified by user from local LM Studio draft #{draft.id}"
        combined_notes = f"{combined_notes}\n{prov_tag}".strip() if combined_notes else prov_tag

        q_payload = {
            "law_firm_id": int(law_firm_id),
            "attorney_id": (
                int(merged["attorney_id"])
                if merged.get("attorney_id")
                else (int(merged["suggested_attorney_id"]) if merged.get("suggested_attorney_id") else None)
            ),
            "family_id": (
                int(merged["family_id"])
                if merged.get("family_id")
                else (int(merged["suggested_family_id"]) if merged.get("suggested_family_id") else None)
            ),
            "application_id": int(default_app_id) if default_app_id else None,
            "jurisdiction_code": jurisdiction_code,
            "stage": str(merged.get("stage") or "Prosecution").strip()[:80],
            "quote_reference": merged.get("quote_reference"),
            "quote_date": qdate,
            "valid_until": valid_until,
            "currency": str(merged.get("currency") or "USD").strip().upper(),
            "fx_rate_to_usd": fx_rate,
            "fx_rate_date": fx_date,
            "status": status_val,
            "source_document_id": merged.get("source_document_id") or (analysis.document_id if analysis else None),
            "notes": combined_notes,
            "line_items": norm_items,
        }
        created_quote = create_quotation(db, q_payload)

        draft.review_status = "verified"
        draft.committed_record_id = int(created_quote["id"])
        draft.reviewed_at = now
        draft.proposed_payload_json = json.dumps(merged, default=str)
        db.add(
            AuditLog(
                action="ai_draft_verified_quotation",
                entity_type="ai_draft",
                entity_id=str(draft.id),
                detail_json=json.dumps({"quotation_id": created_quote["id"], "source_document_id": q_payload["source_document_id"]}),
            )
        )
        db.commit()
        db.refresh(draft)
        out = _serialize_draft(db, draft, analysis, doc)
        out["created_record"] = created_quote
        return out

    if draft.target_entity_type == "deadline":
        app_id = merged.get("application_id") or merged.get("suggested_application_id")
        if not app_id:
            raise HTTPException(
                status_code=400,
                detail="Select a Patent Application before saving this AI deadline draft.",
            )
        app = db.get(PatentApplication, int(app_id))
        if not app or app.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Patent application {app_id} not found.")

        due = _parse_iso_date_safe(merged.get("due_date"))
        if due is None:
            raise HTTPException(
                status_code=400,
                detail="No parseable due date found. Enter a valid YYYY-MM-DD due date before accepting this AI deadline draft.",
            )
        cls_val = str(merged.get("classification") or "statutory_extendable").strip()
        if cls_val not in ("statutory_non_extendable", "statutory_extendable", "annuity", "internal_reminder"):
            raise HTTPException(status_code=400, detail=f"Invalid deadline classification '{cls_val}'.")

        title = str(merged.get("title") or "").strip()[:240]
        if len(title) < 2:
            raise HTTPException(status_code=400, detail="Deadline title must be at least 2 characters.")

        ext_due = _parse_iso_date_safe(merged.get("final_extended_date"))
        reminder_json = normalize_reminder_days_json(merged.get("reminder_days_json"))
        dl_notes = notes or merged.get("notes") or merged.get("confidence_note") or "Committed from AI draft (provisional — verify against official source)."

        # Strictly provisional & ai_extracted (honors SQLite trigger trg_deadlines_ai_must_be_provisional)
        dl = Deadline(
            application_id=app.id,
            title=title,
            classification=cls_val,
            due_date=due,
            final_extended_date=ext_due,
            status="upcoming",
            source_type="ai_extracted",
            verification_status="provisional",
            verified_at=None,
            reminder_days_json=reminder_json,
            notes=dl_notes,
        )
        db.add(dl)
        db.flush()
        db.add(
            DeadlineChangeLog(
                deadline_id=dl.id,
                change_source="ai_draft",
                field_name="created",
                old_value=None,
                new_value=f"provisional due {dl.due_date.isoformat()}",
                reason=f"Accepted AI draft #{draft.id} as provisional deadline (requires manual verification).",
            )
        )
        draft.review_status = "committed_provisional"
        draft.committed_record_id = dl.id
        draft.reviewed_at = now
        draft.proposed_payload_json = json.dumps(merged, default=str)
        db.add(
            AuditLog(
                action="ai_draft_committed_provisional_deadline",
                entity_type="ai_draft",
                entity_id=str(draft.id),
                detail_json=json.dumps({"deadline_id": dl.id, "verification_status": "provisional"}),
            )
        )
        db.commit()
        db.refresh(dl)
        db.refresh(draft)
        out = _serialize_draft(db, draft, analysis, doc)
        out["created_record"] = DeadlineOut.model_validate(dl).model_dump()
        return out

    draft.review_status = "verified"
    draft.reviewed_at = now
    db.add(
        AuditLog(
            action="ai_draft_verified",
            entity_type="ai_draft",
            entity_id=str(draft.id),
            detail_json=json.dumps({"notes": notes}),
        )
    )
    db.commit()
    db.refresh(draft)
    return _serialize_draft(db, draft, analysis, doc)


def reject_ai_draft(db: Session, draft_id: int, reason: str | None = None) -> dict[str, Any]:
    draft = db.get(AIDraft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail=f"AI draft {draft_id} not found.")
    if draft.review_status != "pending_review":
        raise HTTPException(status_code=400, detail=f"AI draft #{draft_id} is already '{draft.review_status}'.")
    draft.review_status = "rejected"
    draft.reviewed_at = datetime.now(timezone.utc)
    analysis = db.get(AIAnalysis, draft.analysis_id)
    doc = db.get(Document, analysis.document_id) if analysis else None
    db.add(
        AuditLog(
            action="ai_draft_rejected",
            entity_type="ai_draft",
            entity_id=str(draft.id),
            detail_json=json.dumps({"reason": reason or "Rejected during review"}),
        )
    )
    db.commit()
    db.refresh(draft)
    return _serialize_draft(db, draft, analysis, doc)
