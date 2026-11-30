from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pymupdf
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import load_config
from app.core.vault import require_vault_online
from app.models.documents_system import AppSetting, AuditLog, Document
from app.models.portfolio import Jurisdiction, PatentApplication, PatentFamily
from app.schemas.domain import FolderImportCommitRequest, SubfolderMappingCommitItem
from app.services.backup_service import create_verified_backup
from app.services.document_service import (
    SUPPORTED_DOC_EXTENSIONS,
    _attach_links_idempotent,
    _compute_vault_relative_path,
    _replace_document_chunks,
    _resolve_vault_file_safe,
    _validate_supported_document_bytes,
    _write_vault_file_atomic,
    extract_document_text_by_ext,
)
from app.services.docx_service import extract_docx_core_date
from app.services.spreadsheet_image_service import extract_xlsx_core_date

KEYWORD_SETTINGS_KEY = "document_type_keywords_json"

DEFAULT_DOCUMENT_TYPES: list[str] = [
    "Invoice",
    "Quotation",
    "Office Action",
    "Receipt",
    "Email",
    "Draft",
    "Assignment",
    "Sequence Listing",
    "Prior Art",
    "Filing",
    "Correspondence",
    "Other",
]

DEFAULT_KEYWORD_RULES: list[dict[str, Any]] = [
    {
        "document_type": "Invoice",
        "keywords": [
            "invoice",
            "inv_",
            "inv-",
            "billing",
            "fee note",
            "debit note",
            "rechnung",
            "facture",
            "hóa đơn",
            "hoa don",
            "发票",
        ],
    },
    {
        "document_type": "Quotation",
        "keywords": [
            "quotation",
            "quote",
            "cost estimate",
            "fee estimate",
            "estimate",
            "proposal",
            "báo giá",
            "bao gia",
            "报价",
            "kostenvoranschlag",
        ],
    },
    {
        "document_type": "Office Action",
        "keywords": [
            "office action",
            "office_action",
            "non-final",
            "final rejection",
            "examination report",
            "exam report",
            "written opinion",
            "search report",
            "notice of allowance",
            "oa_",
            "oa-",
            "审查意见",
            "thông báo xét nghiệm",
            "prüfungsbescheid",
        ],
    },
    {
        "document_type": "Receipt",
        "keywords": [
            "filing receipt",
            "official receipt",
            "electronic receipt",
            "efs receipt",
            "payment receipt",
            "receipt",
            "acknowledgment",
            "acknowledgement",
            "biên lai",
            "收据",
        ],
    },
    {
        "document_type": "Email",
        "keywords": [
            "email",
            "e-mail",
            "correspondence",
            "gmail",
            "outlook",
            "fwd_",
            "fw_",
            "re_",
            "thread",
        ],
    },
    {
        "document_type": "Draft",
        "keywords": [
            "draft",
            "specification",
            "claims",
            "manuscript",
            "markup",
            "redline",
            "bản thảo",
            "ban thao",
            "初稿",
            "entwurf",
        ],
    },
    {
        "document_type": "Assignment",
        "keywords": [
            "assignment",
            "deed",
            "power of attorney",
            "poa",
            "declaration",
            "oath",
        ],
    },
    {
        "document_type": "Sequence Listing",
        "keywords": [
            "sequence listing",
            "seq_list",
            "seqlist",
            "st26",
            "st.26",
            "st25",
        ],
    },
    {
        "document_type": "Prior Art",
        "keywords": [
            "prior art",
            "prior_art",
            "ids",
            "citation",
            "reference",
        ],
    },
    {
        "document_type": "Filing",
        "keywords": [
            "as filed",
            "application as filed",
            "pct request",
            "national phase",
            "filing",
            "đơn sáng chế",
        ],
    },
    {
        "document_type": "Correspondence",
        "keywords": [
            "name change",
            "change of name",
            "strategy",
        ],
    },
]

_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_HIDDEN_EXACT_NAMES = frozenset({"thumbs.db", "desktop.ini", "icon\r", "__macosx"})

_JURISDICTION_FOLDER_ALIASES: list[tuple[str, tuple[str, ...]]] = [
    ("WIPO", ("wipo", "pct", "wo")),
    ("EPO", ("european patent office", "epo", "european", "europe", "ep")),
    ("USPTO", ("united states", "uspto", "u.s.", "usa", "american", "us")),
    ("CIPO", ("cipo", "canadian", "canada", "ca")),
    ("IPOS", ("ipos", "singaporean", "singapore", "sg")),
    ("CNIPA", ("chinese ipo", "cnipa", "sipo", "chinese", "china", "cn", "中国", "国家阶段")),
    ("IPVN", ("ipvn", "noip", "vietnamese", "vietnam", "việt nam", "đơn quốc gia", "vn")),
    ("IPIN", ("indian ipo", "ipin", "indian", "india")),
]

_WHOLE_FAMILY_FOLDER_TERMS: tuple[str, ...] = (
    "strategy",
    "draft",
    "drafts",
    "image",
    "images",
    "figure",
    "figures",
    "drawing",
    "drawings",
    "assignment",
    "deed",
    "name change",
    "change of name",
    "correspondence",
    "admin",
)

_FIRST_FILING_STRONG_TERMS: tuple[str, ...] = (
    "prior to pct",
    "before pct",
    "first filing",
    "first-filing",
    "provisional",
    "priority filing",
    "priority application",
)

_CONTAINER_PHASE_TERMS: tuple[str, ...] = (
    "national phase",
    "national-phase",
    "regional phase",
    "regional-phase",
    "after pct",
)

_PCT_STANDALONE_SECONDARY_TERMS: tuple[str, ...] = (
    "international preliminary report",
    "preliminary report on patentability",
    "iprp",
    "international search report",
    "written opinion",
    "receiving office",
    "pct/isa",
    "pct/ipea",
)

_PCT_PAIRED_SECONDARY_TERMS: tuple[str, ...] = (
    "publication",
    "published",
    "submission",
    "submitted",
    "search report",
    "written opinion",
    "iprp",
    "preliminary report",
    "demand",
    "chapter ii",
    "chapter 2",
    "article 19",
    "article 34",
)


def _paths_overlap(a: Path, b: Path) -> bool:
    ar = a.resolve(strict=False)
    br = b.resolve(strict=False)
    return ar == br or ar.is_relative_to(br) or br.is_relative_to(ar)


def _normalize_keyword_rules(raw_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for item in raw_rules:
        dtype = str(item.get("document_type") or "").strip()[:60]
        if not dtype:
            continue
        seen_kw: set[str] = set()
        kws: list[str] = []
        for raw_kw in item.get("keywords") or []:
            kw = str(raw_kw).strip().lower()
            if kw and kw not in seen_kw:
                seen_kw.add(kw)
                kws.append(kw)
        cleaned.append({"document_type": dtype, "keywords": kws})
    return cleaned


def _available_doc_types(rules: list[dict[str, Any]]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for r in rules:
        dt = r["document_type"]
        if dt not in seen:
            seen.add(dt)
            ordered.append(dt)
    for dt in DEFAULT_DOCUMENT_TYPES:
        if dt not in seen:
            seen.add(dt)
            ordered.append(dt)
    return ordered


def get_keyword_rules(db: Session) -> dict[str, Any]:
    row = db.execute(select(AppSetting).where(AppSetting.key == KEYWORD_SETTINGS_KEY)).scalar_one_or_none()
    is_custom = False
    rules = copy.deepcopy(DEFAULT_KEYWORD_RULES)
    if row and row.value.strip():
        try:
            parsed = json.loads(row.value)
            if isinstance(parsed, list):
                normalized = _normalize_keyword_rules(parsed)
                if normalized:
                    rules = normalized
                    is_custom = True
        except Exception:
            pass
    return {
        "rules": rules,
        "is_custom": is_custom,
        "available_document_types": _available_doc_types(rules),
        "updated_at": row.updated_at.isoformat() if (row and is_custom and row.updated_at) else None,
    }


def save_keyword_rules(db: Session, rules_in: list[dict[str, Any]]) -> dict[str, Any]:
    normalized = _normalize_keyword_rules(rules_in)
    if not normalized:
        raise HTTPException(status_code=400, detail="Provide at least one document type keyword rule.")

    serialized = json.dumps(normalized, ensure_ascii=False)
    row = db.execute(select(AppSetting).where(AppSetting.key == KEYWORD_SETTINGS_KEY)).scalar_one_or_none()
    if row:
        row.value = serialized
    else:
        db.add(AppSetting(key=KEYWORD_SETTINGS_KEY, value=serialized))
    db.add(
        AuditLog(
            action="document_keyword_rules_updated",
            entity_type="settings",
            entity_id=KEYWORD_SETTINGS_KEY,
            detail_json=json.dumps({"rule_count": len(normalized)}, ensure_ascii=False),
        )
    )
    db.commit()
    return get_keyword_rules(db)


def reset_keyword_rules(db: Session) -> dict[str, Any]:
    row = db.execute(select(AppSetting).where(AppSetting.key == KEYWORD_SETTINGS_KEY)).scalar_one_or_none()
    if row:
        db.delete(row)
        db.add(
            AuditLog(
                action="document_keyword_rules_reset",
                entity_type="settings",
                entity_id=KEYWORD_SETTINGS_KEY,
                detail_json=json.dumps({"restored_default_count": len(DEFAULT_KEYWORD_RULES)}),
            )
        )
        db.commit()
    return get_keyword_rules(db)


def _keyword_matches_text(keyword: str, raw_lower: str, spaced_lower: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    if kw.endswith(("_", "-")):
        return bool(re.search(r"(?:^|[/\\_\-\s])" + re.escape(kw), raw_lower))

    if not kw.isascii():
        return kw in raw_lower or kw in spaced_lower

    if re.fullmatch(r"[a-z0-9]+", kw) and len(kw) <= 4:
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", spaced_lower))

    kw_spaced = re.sub(r"[_\-.]+", " ", kw).strip()
    if kw in raw_lower:
        return True
    if kw_spaced and kw_spaced in spaced_lower:
        return True
    return False


def guess_document_type(
    relative_path: str,
    filename: str,
    rules: list[dict[str, Any]],
) -> tuple[str, str | None]:
    """
    Guess document type using keyword rules:
    filename first, then nearest enclosing folder parts innermost-to-outermost.
    """
    fname_lower = filename.lower()
    fname_spaced = re.sub(r"[_\-./\\]+", " ", fname_lower)
    for rule in rules:
        dtype = rule["document_type"]
        for kw in rule.get("keywords") or []:
            if _keyword_matches_text(kw, fname_lower, fname_spaced):
                return dtype, kw

    parent = Path(relative_path).parent
    if parent.as_posix() not in ("", "."):
        for seg in reversed(parent.parts):
            seg_lower = seg.lower()
            seg_spaced = re.sub(r"[_\-./\\]+", " ", seg_lower)
            for rule in rules:
                dtype = rule["document_type"]
                for kw in rule.get("keywords") or []:
                    if _keyword_matches_text(kw, seg_lower, seg_spaced):
                        return dtype, kw

    return "Other", None


def _try_valid_date(year: int, month: int, day: int) -> date | None:
    if not (1980 <= year <= 2099):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def guess_document_date_from_filename(filename: str) -> date | None:
    stem = Path(filename).stem

    for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})[-_.\s](\d{1,2})[-_.\s](\d{1,2})(?!\d)", stem):
        d = _try_valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d is not None:
            return d

    for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})(\d{2})(\d{2})(?!\d)", stem):
        d = _try_valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d is not None:
            return d

    for m in re.finditer(
        r"(?<!\d)(\d{1,2})[-_.\s]+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[-_,.\s]+((?:19|20)\d{2})(?!\d)",
        stem,
        flags=re.IGNORECASE,
    ):
        month_num = _MONTH_MAP.get(m.group(2).lower())
        if month_num:
            d = _try_valid_date(int(m.group(3)), month_num, int(m.group(1)))
            if d is not None:
                return d

    for m in re.finditer(
        r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[-_.\s]+(\d{1,2})[-_,.\s]+((?:19|20)\d{2})(?!\d)",
        stem,
        flags=re.IGNORECASE,
    ):
        month_num = _MONTH_MAP.get(m.group(1).lower())
        if month_num:
            d = _try_valid_date(int(m.group(3)), month_num, int(m.group(2)))
            if d is not None:
                return d

    for m in re.finditer(r"(?<!\d)(\d{1,2})[-_.](\d{1,2})[-_.]((?:19|20)\d{2})(?!\d)", stem):
        first, second, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if first > 12 and second <= 12:
            d = _try_valid_date(year, second, first)
            if d is not None:
                return d
        elif second > 12 and first <= 12:
            d = _try_valid_date(year, first, second)
            if d is not None:
                return d

    return None


def extract_pdf_metadata_date(pdf_path: Path) -> date | None:
    try:
        doc = pymupdf.open(str(pdf_path))
        try:
            meta = doc.metadata or {}
            for key in ("creationDate", "modDate"):
                raw = str(meta.get(key) or "").strip()
                if not raw:
                    continue
                m = re.match(r"^(?:D:)?((?:19|20)\d{2})(\d{2})(\d{2})", raw)
                if m:
                    d = _try_valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                    if d is not None:
                        return d
                m_iso = re.match(r"^((?:19|20)\d{2})-(\d{2})-(\d{2})", raw)
                if m_iso:
                    d = _try_valid_date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
                    if d is not None:
                        return d
        finally:
            doc.close()
    except Exception:
        return None
    return None


def guess_document_date(file_path: Path, ext: str) -> tuple[date | None, str]:
    fn_date = guess_document_date_from_filename(file_path.name)
    if fn_date is not None:
        return fn_date, "filename"
    if ext == ".pdf":
        meta_date = extract_pdf_metadata_date(file_path)
        if meta_date is not None:
            return meta_date, "pdf_metadata"
    elif ext == ".docx":
        docx_date = extract_docx_core_date(file_path)
        if docx_date is not None:
            return docx_date, "docx_metadata"
    elif ext == ".xlsx":
        xlsx_date = extract_xlsx_core_date(file_path)
        if xlsx_date is not None:
            return xlsx_date, "xlsx_metadata"
    return None, "none"


def _is_hidden_or_system_name(name: str) -> bool:
    if not name:
        return True
    if name.startswith(".") or name.startswith("~$"):
        return True
    return name.lower() in _HIDDEN_EXACT_NAMES


def _validate_import_folder_path(folder_path_str: str) -> Path:
    raw = (folder_path_str or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="Folder path is required.")
    candidate = Path(raw).expanduser().resolve(strict=False)
    if not candidate.exists():
        raise HTTPException(status_code=404, detail=f"Folder does not exist: {raw}")
    if not candidate.is_dir():
        raise HTTPException(status_code=400, detail=f"Selected path is not a directory: {raw}")

    cfg = load_config()
    for protected_label, protected_raw in (
        ("Document Vault", cfg.vault_path),
        ("Backup directory", cfg.backup_dir),
        ("Database directory", str(Path(cfg.database_path).expanduser().parent)),
    ):
        if _paths_overlap(candidate, Path(protected_raw).expanduser()):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Cannot import directly from the internal {protected_label} ({protected_raw}). "
                    "Choose a source patent family folder outside the Vault, Backups, and database directory."
                ),
            )
    return candidate


def _phrase_in_text(phrase: str, lower: str, spaced: str) -> bool:
    if not phrase.isascii():
        return phrase in lower or phrase in spaced
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", spaced))


def _strip_pct_context_phrases(text: str) -> str:
    cleaned = re.sub(r"\b(?:prior\s+to|before|after)\s+pct\b", " ", text, flags=re.IGNORECASE)
    return cleaned


def _guess_jurisdiction_from_folder_name(
    folder_basename: str,
    valid_codes: set[str],
    *,
    allow_wipo: bool = True,
) -> str | None:
    stripped = _strip_pct_context_phrases(folder_basename)
    lower = stripped.lower()
    spaced = re.sub(r"[_\-./\\]+", " ", lower)
    spaced_orig = re.sub(r"[_\-./\\]+", " ", stripped)

    for code, aliases in _JURISDICTION_FOLDER_ALIASES:
        if code not in valid_codes:
            continue
        if code == "WIPO" and not allow_wipo:
            continue
        for alias in aliases:
            if not alias.isascii():
                if alias in lower or alias in spaced:
                    return code
            elif len(alias) <= 3 and re.fullmatch(r"[a-z.]+", alias):
                if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", spaced):
                    return code
            else:
                if _phrase_in_text(alias, lower, spaced):
                    return code

    if "IPIN" in valid_codes and (
        re.search(r"(?<![A-Za-z])IN(?![A-Za-z])", spaced_orig)
        or "india" in spaced
        or "indian" in spaced
        or "ipin" in spaced
    ):
        return "IPIN"
    return None


def _guess_application_type_from_subfolder(folder_basename: str) -> str:
    low = folder_basename.lower()
    if "prov" in low:
        return "provisional"
    if "div" in low:
        return "divisional"
    if "cip" in low:
        return "cip"
    if "cont" in low:
        return "continuation"
    if "non_prov" in low or "non-prov" in low or "utility" in low:
        return "direct_non_provisional"
    stripped = _strip_pct_context_phrases(low)
    spaced = re.sub(r"[_\-./\\]+", " ", stripped)
    if _phrase_in_text("pct", stripped, spaced) or _phrase_in_text("wipo", stripped, spaced):
        return "pct"
    return "national_phase"


def _match_existing_application(
    folder_basename: str,
    existing_apps: list[PatentApplication],
    guessed_jur: str | None,
    *,
    first_filing_only: bool = False,
) -> tuple[PatentApplication | None, str | None]:
    norm_folder_alnum = re.sub(r"[^a-z0-9]+", "", folder_basename.lower())
    guessed_app_type = _guess_application_type_from_subfolder(folder_basename)

    # 1. Match by existing application number inside folder basename
    for app in existing_apps:
        app_num = (app.application_number or "").strip()
        if not app_num:
            continue
        norm_app_num = re.sub(r"[^a-z0-9]+", "", app_num.lower())
        if len(norm_app_num) >= 5 and norm_app_num in norm_folder_alnum:
            return app, f"Matched existing application number '{app_num}' ({app.jurisdiction_code})"

    # 2. Match sole existing family application in guessed jurisdiction
    if guessed_jur:
        candidates = [a for a in existing_apps if a.jurisdiction_code == guessed_jur]
        if first_filing_only:
            candidates = [
                a
                for a in candidates
                if (a.application_type or "").lower() not in ("continuation", "divisional", "cip", "national_phase", "pct")
            ]
        if len(candidates) == 1:
            candidate = candidates[0]
            if not (guessed_app_type in ("divisional", "continuation") and candidate.application_type == "provisional"):
                return candidate, f"Matched sole existing {guessed_jur} application in this family"

    return None, None


def _is_first_filing_folder(lower: str, spaced: str, guessed_country: str | None) -> bool:
    if any(_phrase_in_text(term, lower, spaced) for term in _FIRST_FILING_STRONG_TERMS):
        return True
    if _phrase_in_text("priority", lower, spaced) and guessed_country is not None:
        if not any(_phrase_in_text(doc_t, lower, spaced) for doc_t in ("priority document", "priority documents", "priority claim")):
            return True
    return False


def _has_standalone_pct_token(folder_basename: str) -> bool:
    stripped = _strip_pct_context_phrases(folder_basename.lower())
    spaced = re.sub(r"[_\-./\\]+", " ", stripped)
    return _phrase_in_text("pct", stripped, spaced) or _phrase_in_text("wipo", stripped, spaced)


def _classify_folder_standalone(
    folder_rel: str,
    existing_apps: list[PatentApplication],
    valid_jurisdictions: set[str],
    child_dir_count: int,
) -> dict[str, Any]:
    """
    Classify one folder based purely on its own basename + child structure (Pass 1).
    Returns a classification dict with 'kind' indicating whether Pass 2 post-linking applies.
    """
    leaf = Path(folder_rel).name
    lower = leaf.lower()
    spaced = re.sub(r"[_\-./\\]+", " ", lower)
    depth = len(Path(folder_rel).parts)

    # Rule 1: First-filing / priority folders ("prior to PCT", "first filing", "provisional", "priority")
    guessed_country = _guess_jurisdiction_from_folder_name(leaf, valid_jurisdictions, allow_wipo=False)
    if _is_first_filing_folder(lower, spaced, guessed_country):
        matched_app, match_reason = _match_existing_application(
            leaf, existing_apps, guessed_country, first_filing_only=True
        )
        if matched_app is not None:
            return {
                "kind": "existing",
                "subfolder_name": folder_rel,
                "depth": depth,
                "mode": "existing",
                "existing_application_id": matched_app.id,
                "same_as_subfolder": None,
                "new_jurisdiction_code": matched_app.jurisdiction_code,
                "new_application_type": matched_app.application_type,
                "new_title": leaf,
                "requires_type_confirmation": False,
                "type_confirmed": True,
                "suggested_application_type": matched_app.application_type,
                "guess_reason": match_reason,
            }
        suggested_type = "provisional" if "prov" in lower else "direct_non_provisional"
        return {
            "kind": "create_first_filing",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "create_new",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": guessed_country,
            "new_application_type": None,  # User must confirm Provisional vs Direct Non-Provisional
            "new_title": leaf,
            "requires_type_confirmation": True,
            "type_confirmed": False,
            "suggested_application_type": suggested_type,
            "guess_reason": (
                f"First filing detected ({guessed_country or 'pick country'}) — confirm application type "
                "(drives the 12-month priority deadline)."
            ),
        }

    # Rule 2: Explicit application-number match inside folder name
    norm_folder_alnum = re.sub(r"[^a-z0-9]+", "", leaf.lower())
    for app in existing_apps:
        app_num = (app.application_number or "").strip()
        norm_app = re.sub(r"[^a-z0-9]+", "", app_num.lower()) if app_num else ""
        if len(norm_app) >= 5 and norm_app in norm_folder_alnum:
            return {
                "kind": "existing",
                "subfolder_name": folder_rel,
                "depth": depth,
                "mode": "existing",
                "existing_application_id": app.id,
                "same_as_subfolder": None,
                "new_jurisdiction_code": app.jurisdiction_code,
                "new_application_type": app.application_type,
                "new_title": leaf,
                "requires_type_confirmation": False,
                "type_confirmed": True,
                "suggested_application_type": app.application_type,
                "guess_reason": f"Matched existing application number '{app_num}' ({app.jurisdiction_code})",
            }

    # Rule 3: Container folder holding other folders (e.g., "6_National phase after PCT")
    if child_dir_count >= 1 and any(_phrase_in_text(t, lower, spaced) for t in _CONTAINER_PHASE_TERMS):
        if guessed_country is None and not _has_standalone_pct_token(leaf):
            return {
                "kind": "family",
                "subfolder_name": folder_rel,
                "depth": depth,
                "mode": "family",
                "existing_application_id": None,
                "same_as_subfolder": None,
                "new_jurisdiction_code": None,
                "new_application_type": None,
                "new_title": leaf,
                "requires_type_confirmation": False,
                "type_confirmed": True,
                "suggested_application_type": None,
                "guess_reason": "Container folder holding child folders — loose files link to Whole family",
            }

    # Rule 4: Whole-family folders (strategy, drafts, images/figures, assignment/deed, name change, correspondence)
    if any(_phrase_in_text(term, lower, spaced) for term in _WHOLE_FAMILY_FOLDER_TERMS):
        return {
            "kind": "family",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "family",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": None,
            "new_application_type": None,
            "new_title": leaf,
            "requires_type_confirmation": False,
            "type_confirmed": True,
            "suggested_application_type": None,
            "guess_reason": "Matched general/family folder category — links to Whole family",
        }

    # Rule 5: Secondary PCT folder (IPRP, written opinion, publication, receiving office submission, search report)
    is_pct_token = _has_standalone_pct_token(leaf)
    has_standalone_sec = any(_phrase_in_text(t, lower, spaced) for t in _PCT_STANDALONE_SECONDARY_TERMS)
    has_paired_sec = is_pct_token and any(_phrase_in_text(t, lower, spaced) for t in _PCT_PAIRED_SECONDARY_TERMS)
    if has_standalone_sec or has_paired_sec:
        return {
            "kind": "pct_secondary",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "create_new",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": "WIPO" if "WIPO" in valid_jurisdictions else None,
            "new_application_type": "pct",
            "new_title": leaf,
            "requires_type_confirmation": False,
            "type_confirmed": True,
            "suggested_application_type": "pct",
            "guess_reason": "Secondary PCT/international phase folder",
        }

    # Rule 6: Primary PCT folder (e.g., "4_PCT application")
    if is_pct_token and "WIPO" in valid_jurisdictions:
        matched_wipo, match_reason = _match_existing_application(leaf, existing_apps, "WIPO")
        if matched_wipo is not None:
            return {
                "kind": "pct_primary",
                "subfolder_name": folder_rel,
                "depth": depth,
                "mode": "existing",
                "existing_application_id": matched_wipo.id,
                "same_as_subfolder": None,
                "new_jurisdiction_code": "WIPO",
                "new_application_type": matched_wipo.application_type,
                "new_title": leaf,
                "requires_type_confirmation": False,
                "type_confirmed": True,
                "suggested_application_type": matched_wipo.application_type,
                "guess_reason": match_reason,
            }
        return {
            "kind": "pct_primary",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "create_new",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": "WIPO",
            "new_application_type": "pct",
            "new_title": leaf,
            "requires_type_confirmation": False,
            "type_confirmed": True,
            "suggested_application_type": "pct",
            "guess_reason": "Main PCT application folder (WIPO · pct)",
        }

    # Rule 7: Generic container without explicit jurisdiction if holding multiple sub-folders
    if child_dir_count >= 2 and guessed_country is None:
        return {
            "kind": "family",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "family",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": None,
            "new_application_type": None,
            "new_title": leaf,
            "requires_type_confirmation": False,
            "type_confirmed": True,
            "suggested_application_type": None,
            "guess_reason": "Container folder holding subfolders — loose files link to Whole family",
        }

    # Rule 8: Specific country / national-phase folder (e.g., "EPO", "Chinese IPO", "USPTO", "Indian IPO")
    if guessed_country:
        matched_app, match_reason = _match_existing_application(leaf, existing_apps, guessed_country)
        app_type = _guess_application_type_from_subfolder(leaf)
        if matched_app is not None:
            return {
                "kind": "country_app",
                "subfolder_name": folder_rel,
                "depth": depth,
                "mode": "existing",
                "existing_application_id": matched_app.id,
                "same_as_subfolder": None,
                "new_jurisdiction_code": guessed_country,
                "new_application_type": matched_app.application_type,
                "new_title": leaf,
                "requires_type_confirmation": False,
                "type_confirmed": True,
                "suggested_application_type": matched_app.application_type,
                "guess_reason": match_reason,
            }
        return {
            "kind": "country_app",
            "subfolder_name": folder_rel,
            "depth": depth,
            "mode": "create_new",
            "existing_application_id": None,
            "same_as_subfolder": None,
            "new_jurisdiction_code": guessed_country,
            "new_application_type": app_type,
            "new_title": leaf,
            "requires_type_confirmation": False,
            "type_confirmed": True,
            "suggested_application_type": app_type,
            "guess_reason": f"Guessed {guessed_country} ({app_type}) from folder name",
        }

    # Rule 9: Unrecognized folder (will inherit nearest mapped parent in Pass 2 if nested)
    return {
        "kind": "inherit_candidate",
        "subfolder_name": folder_rel,
        "depth": depth,
        "mode": "create_new",
        "existing_application_id": None,
        "same_as_subfolder": None,
        "new_jurisdiction_code": None,
        "new_application_type": "national_phase",
        "new_title": leaf,
        "requires_type_confirmation": False,
        "type_confirmed": True,
        "suggested_application_type": "national_phase",
        "guess_reason": "Unrecognized folder — choose existing app, jurisdiction, Whole family, or Exclude",
    }


def _resolve_folder_mappings(
    subfolder_stats: dict[str, dict[str, Any]],
    existing_apps: list[PatentApplication],
    valid_jurisdictions: set[str],
) -> list[dict[str, Any]]:
    """
    Two-pass subfolder mapper for arbitrarily nested folders:
    Pass 1 classifies each folder containing files by its own name and structure.
    Pass 2 links secondary PCT folders to the main PCT folder ('same_as') and lets
    unrecognized child folders default to their nearest mapped ancestor.
    """
    ordered_folders = sorted(subfolder_stats.keys(), key=lambda p: (len(Path(p).parts), p.lower()))
    guesses: dict[str, dict[str, Any]] = {}

    for folder_rel in ordered_folders:
        st = subfolder_stats[folder_rel]
        g = _classify_folder_standalone(
            folder_rel,
            existing_apps,
            valid_jurisdictions,
            child_dir_count=st["child_dir_count"],
        )
        g["file_count"] = st["total"]
        g["supported_file_count"] = st["supported"]
        g["parent_subfolder"] = None
        guesses[folder_rel] = g

    # Populate nearest mapped ancestor for UI hierarchy display
    mapped_set = set(ordered_folders)
    for folder_rel in ordered_folders:
        cur = Path(folder_rel).parent
        while cur.as_posix() not in ("", "."):
            anc = cur.as_posix()
            if anc in mapped_set:
                guesses[folder_rel]["parent_subfolder"] = anc
                break
            cur = cur.parent

    # Pass 2a: Link secondary PCT folders -> main PCT folder via mode="same_as"
    pct_primaries = [f for f in ordered_folders if guesses[f]["kind"] == "pct_primary"]
    pct_secondaries = [f for f in ordered_folders if guesses[f]["kind"] == "pct_secondary"]

    main_pct_folder: str | None = None
    if pct_primaries:
        main_pct_folder = next(
            (f for f in pct_primaries if "app" in Path(f).name.lower() or "fil" in Path(f).name.lower()),
            pct_primaries[0],
        )
        for pf in pct_primaries:
            if pf != main_pct_folder:
                guesses[pf]["mode"] = "same_as"
                guesses[pf]["same_as_subfolder"] = main_pct_folder
                guesses[pf]["guess_reason"] = f"Grouped with main PCT folder '{main_pct_folder}'"
    elif pct_secondaries:
        main_pct_folder = pct_secondaries[0]
        matched_wipo, wipo_reason = _match_existing_application(Path(main_pct_folder).name, existing_apps, "WIPO")
        if matched_wipo is not None:
            guesses[main_pct_folder]["mode"] = "existing"
            guesses[main_pct_folder]["existing_application_id"] = matched_wipo.id
            guesses[main_pct_folder]["guess_reason"] = wipo_reason
        else:
            guesses[main_pct_folder]["mode"] = "create_new"
            guesses[main_pct_folder]["new_jurisdiction_code"] = "WIPO" if "WIPO" in valid_jurisdictions else None
            guesses[main_pct_folder]["new_application_type"] = "pct"
            guesses[main_pct_folder]["guess_reason"] = "Main PCT folder (create WIPO PCT application)"

    if main_pct_folder:
        for sf in pct_secondaries:
            if sf == main_pct_folder:
                continue
            guesses[sf]["mode"] = "same_as"
            guesses[sf]["same_as_subfolder"] = main_pct_folder
            guesses[sf]["guess_reason"] = f"Same PCT application as '{main_pct_folder}'"

    # Pass 2b: Inherit nearest mapped parent (or recognizable unmapped ancestor) for generic nested subfolders
    unmapped_ancestor_owner: dict[str, str] = {}
    for folder_rel in ordered_folders:
        g = guesses[folder_rel]
        if g["kind"] != "inherit_candidate":
            continue

        nearest_parent = g["parent_subfolder"]
        if nearest_parent:
            pg = guesses[nearest_parent]
            if pg["mode"] == "family":
                g["mode"] = "family"
                g["guess_reason"] = f"Inherited 'Whole family' from parent '{nearest_parent}'"
            elif pg["mode"] == "excluded":
                g["mode"] = "excluded"
                g["guess_reason"] = f"Excluded like parent '{nearest_parent}'"
            else:
                target_root = pg["same_as_subfolder"] if pg["mode"] == "same_as" and pg.get("same_as_subfolder") else nearest_parent
                g["mode"] = "same_as"
                g["same_as_subfolder"] = target_root
                g["guess_reason"] = f"Defaults to same application as parent folder '{target_root}'"
            continue

        # No ancestor had loose files; inspect unmapped ancestor directory names bottom-up
        cur = Path(folder_rel).parent
        while cur.as_posix() not in ("", "."):
            anc_rel = cur.as_posix()
            anc_guess = _classify_folder_standalone(anc_rel, existing_apps, valid_jurisdictions, child_dir_count=1)
            if anc_guess["kind"] != "inherit_candidate":
                if anc_guess["mode"] == "family":
                    g["mode"] = "family"
                    g["guess_reason"] = f"Inherited 'Whole family' from ancestor folder '{anc_rel}'"
                elif anc_rel in unmapped_ancestor_owner:
                    owner = unmapped_ancestor_owner[anc_rel]
                    g["mode"] = "same_as"
                    g["same_as_subfolder"] = owner
                    g["guess_reason"] = f"Same {anc_guess.get('new_jurisdiction_code') or anc_rel} application as '{owner}'"
                else:
                    unmapped_ancestor_owner[anc_rel] = folder_rel
                    for k in (
                        "mode",
                        "existing_application_id",
                        "new_jurisdiction_code",
                        "new_application_type",
                        "requires_type_confirmation",
                        "type_confirmed",
                        "suggested_application_type",
                    ):
                        g[k] = anc_guess[k]
                    g["guess_reason"] = f"Inherited from ancestor '{anc_rel}': {anc_guess['guess_reason']}"
                break
            cur = cur.parent

    out: list[dict[str, Any]] = []
    for folder_rel in sorted(subfolder_stats.keys(), key=lambda p: p.lower()):
        row = dict(guesses[folder_rel])
        row.pop("kind", None)
        out.append(row)
    return out


def _inspect_supported_file(full_path: Path, ext: str) -> tuple[bool, bytes | None, str | None]:
    try:
        raw_bytes = full_path.read_bytes()
    except OSError as exc:
        return False, None, f"Cannot read file: {exc}"

    try:
        _ext, _mime = _validate_supported_document_bytes(raw_bytes, full_path.name)
    except HTTPException as exc:
        return False, None, str(exc.detail)

    if ext == ".pdf":
        try:
            pdf_doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
            try:
                _ = pdf_doc.page_count
            finally:
                pdf_doc.close()
        except Exception as exc:
            return False, None, f"Corrupted or unreadable PDF: {exc}"

    return True, raw_bytes, None


def pick_folder_dialog(
    runner: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    """Open macOS native Finder folder chooser dialog cleanly without leaving Python."""
    if sys.platform != "darwin":
        raise HTTPException(
            status_code=400,
            detail="Native Finder folder chooser is only supported on macOS; enter the folder path directly.",
        )

    def _default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=180)

    exec_cmd = runner or _default_runner
    res = exec_cmd(
        [
            "/usr/bin/osascript",
            "-e",
            'POSIX path of (choose folder with prompt "Select Patent Family Folder to Import")',
        ]
    )
    returncode = getattr(res, "returncode", 1)
    stdout = (getattr(res, "stdout", "") or "").strip()
    stderr = (getattr(res, "stderr", "") or "").strip()
    if returncode == 0 and stdout:
        normalized = stdout.rstrip("/") or "/"
        return {"cancelled": False, "folder_path": normalized}
    if "-128" in stderr or "user canceled" in stderr.lower():
        return {"cancelled": True, "folder_path": None}
    raise HTTPException(status_code=500, detail=f"Folder chooser failed: {stderr or 'Unknown macOS dialog error'}")


def preview_family_folder_import(
    db: Session,
    *,
    family_id: int,
    folder_path: str,
) -> dict[str, Any]:
    """
    Strictly read-only scan of a local patent family folder at any nesting depth.
    Produces editable guesses and writes NOTHING to SQLite or Vault.
    """
    fam = db.get(PatentFamily, family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Patent family {family_id} not found.")

    root = _validate_import_folder_path(folder_path)
    cfg = load_config()
    vault_health_state = "unknown"
    try:
        from app.core.vault import check_vault_health

        vh = check_vault_health(db=db)
        vault_health_state = vh["state"]
    except Exception:
        pass

    existing_apps = list(
        db.execute(
            select(PatentApplication)
            .where(PatentApplication.family_id == fam.id, PatentApplication.deleted_at.is_(None))
            .order_by(PatentApplication.id.asc())
        )
        .scalars()
        .all()
    )
    jurisdictions = list(db.execute(select(Jurisdiction).order_by(Jurisdiction.code.asc())).scalars().all())
    valid_jur_codes = {j.code for j in jurisdictions}

    kw_info = get_keyword_rules(db)
    rules = kw_info["rules"]

    existing_by_sha: dict[str, tuple[int, str, str]] = {}
    for row in db.execute(select(Document.id, Document.title, Document.vault_relative_path, Document.sha256_hash)).all():
        existing_by_sha.setdefault(row.sha256_hash, (int(row.id), str(row.title), str(row.vault_relative_path)))

    files_out: list[dict[str, Any]] = []
    seen_batch_sha: dict[str, str] = {}
    first_idx_by_sha: dict[str, int] = {}
    subfolder_stats: dict[str, dict[str, Any]] = {}
    skipped_hidden_count = 0

    for dirpath, dirs, filenames in os.walk(root, followlinks=False):
        kept_dirs: list[str] = []
        for dname in sorted(dirs):
            dpath = Path(dirpath) / dname
            if _is_hidden_or_system_name(dname) or dpath.is_symlink():
                skipped_hidden_count += 1
                continue
            kept_dirs.append(dname)
        dirs[:] = kept_dirs

        cur_rel = Path(dirpath).relative_to(root).as_posix()
        cur_subfolder = "" if cur_rel == "." else cur_rel

        for fname in sorted(filenames):
            if _is_hidden_or_system_name(fname):
                skipped_hidden_count += 1
                continue

            full_path = Path(dirpath) / fname
            rel_path = full_path.relative_to(root).as_posix()
            parts = full_path.relative_to(root).parts
            subfolder_name = "" if len(parts) == 1 else Path(*parts[:-1]).as_posix()

            if subfolder_name:
                stats = subfolder_stats.setdefault(
                    subfolder_name,
                    {"total": 0, "supported": 0, "child_dir_count": len(kept_dirs)},
                )
                stats["total"] += 1
                stats["child_dir_count"] = len(kept_dirs)

            ext = full_path.suffix.lower()

            if full_path.is_symlink():
                files_out.append(
                    {
                        "relative_path": rel_path,
                        "filename": fname,
                        "subfolder_name": subfolder_name,
                        "file_size_bytes": 0,
                        "extension": ext or "(none)",
                        "sha256_hash": None,
                        "status": "unsupported",
                        "status_reason": "Symbolic links are skipped for safety.",
                        "duplicate_scope": "none",
                        "in_import_duplicate_paths": [],
                        "duplicate_of_document_id": None,
                        "duplicate_of_title": None,
                        "duplicate_of_relative_path": None,
                        "include": False,
                        "document_type": "Other",
                        "matched_keyword": None,
                        "document_date": None,
                        "document_date_source": "none",
                        "link_mode": "family" if not subfolder_name else "subfolder",
                        "link_application_id": None,
                    }
                )
                continue

            try:
                file_size = full_path.stat().st_size
            except OSError:
                file_size = 0

            if ext not in SUPPORTED_DOC_EXTENSIONS:
                guessed_type, matched_kw = guess_document_type(rel_path, fname, rules)
                files_out.append(
                    {
                        "relative_path": rel_path,
                        "filename": fname,
                        "subfolder_name": subfolder_name,
                        "file_size_bytes": file_size,
                        "extension": ext or "(none)",
                        "sha256_hash": None,
                        "status": "unsupported",
                        "status_reason": (
                            f"Unsupported file type '{ext or 'no extension'}' "
                            "(supported: .pdf, .docx, .xlsx, .png, .jpg/.jpeg)."
                        ),
                        "duplicate_scope": "none",
                        "in_import_duplicate_paths": [],
                        "duplicate_of_document_id": None,
                        "duplicate_of_title": None,
                        "duplicate_of_relative_path": None,
                        "include": False,
                        "document_type": guessed_type,
                        "matched_keyword": matched_kw,
                        "document_date": None,
                        "document_date_source": "none",
                        "link_mode": "family" if not subfolder_name else "subfolder",
                        "link_application_id": None,
                    }
                )
                continue

            ok, raw_bytes, err_reason = _inspect_supported_file(full_path, ext)
            if not ok or raw_bytes is None:
                guessed_type, matched_kw = guess_document_type(rel_path, fname, rules)
                files_out.append(
                    {
                        "relative_path": rel_path,
                        "filename": fname,
                        "subfolder_name": subfolder_name,
                        "file_size_bytes": file_size,
                        "extension": ext,
                        "sha256_hash": None,
                        "status": "unsupported",
                        "status_reason": err_reason or "Unreadable file.",
                        "duplicate_scope": "none",
                        "in_import_duplicate_paths": [],
                        "duplicate_of_document_id": None,
                        "duplicate_of_title": None,
                        "duplicate_of_relative_path": None,
                        "include": False,
                        "document_type": guessed_type,
                        "matched_keyword": matched_kw,
                        "document_date": None,
                        "document_date_source": "none",
                        "link_mode": "family" if not subfolder_name else "subfolder",
                        "link_application_id": None,
                    }
                )
                continue

            if subfolder_name:
                subfolder_stats[subfolder_name]["supported"] += 1

            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            status = "new"
            status_reason: str | None = None
            duplicate_scope = "none"
            dup_doc_id: int | None = None
            dup_doc_title: str | None = None
            dup_rel_path: str | None = None
            include = True

            if sha256 in existing_by_sha:
                dup_doc_id, dup_doc_title, dup_vault_rel = existing_by_sha[sha256]
                status = "duplicate"
                duplicate_scope = "vault"
                status_reason = (
                    f"Exact SHA-256 duplicate of existing Vault document #{dup_doc_id} ('{dup_doc_title}' at {dup_vault_rel})"
                )
                include = False
            elif sha256 in seen_batch_sha:
                dup_rel_path = seen_batch_sha[sha256]
                status = "duplicate"
                duplicate_scope = "within_import"
                status_reason = f"Exact duplicate within this import of '{dup_rel_path}'"
                include = False
                first_idx = first_idx_by_sha.get(sha256)
                if first_idx is not None:
                    files_out[first_idx]["in_import_duplicate_paths"].append(rel_path)
            else:
                seen_batch_sha[sha256] = rel_path
                first_idx_by_sha[sha256] = len(files_out)

            guessed_type, matched_kw = guess_document_type(rel_path, fname, rules)
            guessed_date, date_source = guess_document_date(full_path, ext)

            files_out.append(
                {
                    "relative_path": rel_path,
                    "filename": fname,
                    "subfolder_name": subfolder_name,
                    "file_size_bytes": len(raw_bytes),
                    "extension": ext,
                    "sha256_hash": sha256,
                    "status": status,
                    "status_reason": status_reason,
                    "duplicate_scope": duplicate_scope,
                    "in_import_duplicate_paths": [],
                    "duplicate_of_document_id": dup_doc_id,
                    "duplicate_of_title": dup_doc_title,
                    "duplicate_of_relative_path": dup_rel_path,
                    "include": include,
                    "document_type": guessed_type,
                    "matched_keyword": matched_kw,
                    "document_date": guessed_date.isoformat() if guessed_date else None,
                    "document_date_source": date_source,
                    "link_mode": "family" if not subfolder_name else "subfolder",
                    "link_application_id": None,
                }
            )

        # Avoid unused variable warning
        _ = cur_subfolder

    subfolder_mappings_out = _resolve_folder_mappings(
        subfolder_stats,
        existing_apps,
        valid_jur_codes,
    )

    new_count = sum(1 for f in files_out if f["status"] == "new")
    dup_count = sum(1 for f in files_out if f["status"] == "duplicate")
    vault_dup_count = sum(1 for f in files_out if f["duplicate_scope"] == "vault")
    in_import_dup_count = sum(1 for f in files_out if f["duplicate_scope"] == "within_import")
    unsup_count = sum(1 for f in files_out if f["status"] == "unsupported")
    selected_count = sum(1 for f in files_out if f["include"])

    return {
        "family": {
            "id": fam.id,
            "internal_ref": fam.internal_ref,
            "title": fam.title,
            "short_name": fam.short_name,
        },
        "folder_path": str(root),
        "vault_online": vault_health_state == "online",
        "vault_state": vault_health_state,
        "backup_dir": cfg.backup_dir,
        "existing_applications": [
            {
                "id": a.id,
                "jurisdiction_code": a.jurisdiction_code,
                "application_type": a.application_type,
                "application_number": a.application_number,
                "title": a.title,
                "status": a.status,
            }
            for a in existing_apps
        ],
        "jurisdictions": [{"code": j.code, "name": j.name} for j in jurisdictions],
        "available_document_types": kw_info["available_document_types"],
        "subfolder_mappings": subfolder_mappings_out,
        "files": files_out,
        "summary": {
            "total_listed": len(files_out),
            "new_count": new_count,
            "duplicate_count": dup_count,
            "vault_duplicate_count": vault_dup_count,
            "in_import_duplicate_count": in_import_dup_count,
            "unsupported_count": unsup_count,
            "skipped_hidden_count": skipped_hidden_count,
            "selected_by_default_count": selected_count,
        },
    }


def _resolve_folder_file_safe(root: Path, relative_path: str) -> Path:
    candidate = (root / relative_path).resolve(strict=False)
    if not candidate.is_relative_to(root):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file path outside selected folder boundary: {relative_path}",
        )
    if candidate.is_symlink() or not candidate.is_file():
        raise HTTPException(
            status_code=400,
            detail=f"Source file is missing or not a regular file: {relative_path}",
        )
    return candidate


def _resolve_mapping_chain(
    subfolder_name: str,
    mapping_by_subfolder: dict[str, SubfolderMappingCommitItem],
) -> SubfolderMappingCommitItem:
    if not subfolder_name or subfolder_name not in mapping_by_subfolder:
        raise HTTPException(
            status_code=400,
            detail=f"Missing subfolder mapping for '{subfolder_name}'.",
        )
    cur_name = subfolder_name
    visited: list[str] = []
    while True:
        if cur_name in visited:
            cycle_str = " -> ".join([*visited, cur_name])
            raise HTTPException(
                status_code=400,
                detail=f"Circular 'Same application as' folder mapping detected: {cycle_str}.",
            )
        visited.append(cur_name)
        m = mapping_by_subfolder.get(cur_name)
        if m is None:
            raise HTTPException(
                status_code=400,
                detail=f"Folder '{visited[-2]}' points to unknown target folder '{cur_name}'.",
            )
        if m.mode != "same_as":
            return m
        if not m.same_as_subfolder:
            raise HTTPException(
                status_code=400,
                detail=f"Choose a target folder for '{m.subfolder_name}' ('Same application as').",
            )
        cur_name = m.same_as_subfolder


def commit_family_folder_import(
    db: Session,
    payload: FolderImportCommitRequest,
) -> dict[str, Any]:
    """
    Execute a confirmed patent family folder import:
    1. Validate all selections, subfolder chains (including same_as & excluded), and first-filing types upfront.
    2. Create & verify a full backup archive FIRST (aborting cleanly if backup fails).
    3. Create user-confirmed new applications (leaving application numbers & dates blank).
    4. Copy (NEVER move or modify) selected PDF/.docx/.xlsx/.png/.jpg files into Vault,
       record original_source_path, index text/OCR, and link entities.
    5. Log batch summary to audit_log and return an import report.
    Never creates invoices, quotations, or deadline rows automatically.
    """
    health = require_vault_online(db, write=True)
    vault_root = Path(health["vault_path"]).expanduser().resolve()

    fam = db.get(PatentFamily, payload.family_id)
    if not fam or fam.deleted_at is not None:
        raise HTTPException(status_code=404, detail=f"Patent family {payload.family_id} not found.")

    root = _validate_import_folder_path(payload.folder_path)
    mapping_by_subfolder = {m.subfolder_name: m for m in payload.subfolder_mappings}
    family_apps = {
        a.id: a
        for a in db.execute(
            select(PatentApplication).where(
                PatentApplication.family_id == fam.id,
                PatentApplication.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    }
    valid_jurisdictions = {j.code for j in db.execute(select(Jurisdiction)).scalars().all()}

    active_rows: list[Any] = []
    skipped_folder_excluded = 0
    for item in payload.files:
        if not item.include:
            continue
        if item.link_mode == "subfolder" and item.subfolder_name:
            direct_m = mapping_by_subfolder.get(item.subfolder_name)
            if direct_m and direct_m.mode == "excluded":
                skipped_folder_excluded += 1
                continue
        active_rows.append(item)

    if not active_rows:
        raise HTTPException(status_code=400, detail="Select at least one non-excluded file to import before confirming.")

    validated_sources: list[tuple[Any, Path, bytes, str, str, SubfolderMappingCommitItem | None]] = []
    needed_create_subfolders: dict[str, SubfolderMappingCommitItem] = {}

    for item in active_rows:
        source_path = _resolve_folder_file_safe(root, item.relative_path)
        raw_bytes = source_path.read_bytes()
        ext, mime_type = _validate_supported_document_bytes(raw_bytes, source_path.name)

        resolved_root_m: SubfolderMappingCommitItem | None = None
        if item.link_mode == "application":
            if item.link_application_id not in family_apps:
                raise HTTPException(
                    status_code=400,
                    detail=f"Target application #{item.link_application_id} for '{item.relative_path}' does not belong to {fam.internal_ref}.",
                )
        elif item.link_mode == "subfolder":
            resolved_root_m = _resolve_mapping_chain(item.subfolder_name, mapping_by_subfolder)
            if resolved_root_m.mode == "excluded":
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Folder '{item.subfolder_name}' maps via 'Same application as' to excluded folder "
                        f"'{resolved_root_m.subfolder_name}'. Change its mapping or exclude it too."
                    ),
                )
            if resolved_root_m.mode == "existing":
                if resolved_root_m.existing_application_id not in family_apps:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Subfolder '{resolved_root_m.subfolder_name}' maps to invalid application ID {resolved_root_m.existing_application_id}.",
                    )
            elif resolved_root_m.mode == "create_new":
                if not resolved_root_m.new_jurisdiction_code or resolved_root_m.new_jurisdiction_code not in valid_jurisdictions:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Choose a valid jurisdiction for new application from subfolder '{resolved_root_m.subfolder_name}'.",
                    )
                if resolved_root_m.requires_type_confirmation and (
                    not resolved_root_m.type_confirmed or not (resolved_root_m.new_application_type or "").strip()
                ):
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Confirm the application type for first-filing folder '{resolved_root_m.subfolder_name}' "
                            "before importing (drives the 12-month priority deadline)."
                        ),
                    )
                if not (resolved_root_m.new_application_type or "").strip():
                    raise HTTPException(
                        status_code=400,
                        detail=f"Choose an application type for '{resolved_root_m.subfolder_name}'.",
                    )
                needed_create_subfolders[resolved_root_m.subfolder_name] = resolved_root_m

        validated_sources.append((item, source_path, raw_bytes, ext, mime_type, resolved_root_m))

    # STEP 1 (MANDATORY): Create verified backup BEFORE mutating DB or Vault
    backup_res = create_verified_backup(
        db,
        include_vault=True,
        notes=f"Pre-import automatic backup before importing folder '{root.name}' into {fam.internal_ref}",
    )
    if backup_res.get("verification_status") != "verified":
        raise HTTPException(
            status_code=500,
            detail="Pre-import verified backup did not pass verification; folder import aborted safely.",
        )

    written_vault_paths: list[Path] = []
    created_apps_by_subfolder: dict[str, PatentApplication] = {}
    created_apps_out: list[dict[str, Any]] = []
    imported_docs_out: list[dict[str, Any]] = []
    linked_existing_out: list[dict[str, Any]] = []
    pdf_imported_count = 0
    docx_imported_count = 0
    xlsx_imported_count = 0
    image_imported_count = 0
    ocr_applied_count = 0
    skipped_duplicates = sum(1 for f in payload.files if not f.include and f.status == "duplicate")
    skipped_unsupported = sum(1 for f in payload.files if not f.include and f.status == "unsupported")
    skipped_excluded = (
        sum(1 for f in payload.files if not f.include and f.status not in ("duplicate", "unsupported"))
        + skipped_folder_excluded
    )

    try:
        # STEP 2: Create one user-confirmed application per needed create_new root mapping
        for m in payload.subfolder_mappings:
            if m.mode != "create_new" or m.subfolder_name not in needed_create_subfolders:
                continue
            new_app = PatentApplication(
                family_id=fam.id,
                jurisdiction_code=m.new_jurisdiction_code,  # validated above
                application_type=(m.new_application_type or "national_phase").strip()[:40],
                title=(m.new_title or Path(m.subfolder_name).name).strip()[:300],
                application_number=None,
                filing_date=None,
                effective_priority_date=None,
                publication_date=None,
                grant_date=None,
                expiration_date=None,
                status="pending",
                notes=(
                    f"Created from imported folder '{m.subfolder_name}'. "
                    "Fill in application number and filing dates manually."
                ),
            )
            db.add(new_app)
            db.flush()
            created_apps_by_subfolder[m.subfolder_name] = new_app
            created_apps_out.append(
                {
                    "id": new_app.id,
                    "subfolder_name": m.subfolder_name,
                    "jurisdiction_code": new_app.jurisdiction_code,
                    "application_type": new_app.application_type,
                    "title": new_app.title,
                    "application_number": new_app.application_number,
                    "filing_date": None,
                }
            )
            db.add(
                AuditLog(
                    action="application_created_via_folder_import",
                    entity_type="patent_application",
                    entity_id=str(new_app.id),
                    detail_json=json.dumps(
                        {
                            "family_id": fam.id,
                            "subfolder_name": m.subfolder_name,
                            "jurisdiction_code": new_app.jurisdiction_code,
                            "application_type": new_app.application_type,
                        },
                        ensure_ascii=False,
                    ),
                )
            )

        docs_by_sha: dict[str, Document] = {
            d.sha256_hash: d for d in db.execute(select(Document)).scalars().all()
        }

        # STEP 3: Copy selected files into Vault (originals untouched), index text/OCR, link entities
        for item, source_path, raw_bytes, ext, mime_type, resolved_root_m in validated_sources:
            sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

            if item.link_mode == "application" and item.link_application_id is not None:
                target_family_ids: list[int] = []
                target_app_ids: list[int] = [int(item.link_application_id)]
            elif item.link_mode == "subfolder" and resolved_root_m is not None:
                if resolved_root_m.mode == "existing" and resolved_root_m.existing_application_id is not None:
                    target_family_ids = []
                    target_app_ids = [int(resolved_root_m.existing_application_id)]
                elif resolved_root_m.mode == "create_new":
                    target_family_ids = []
                    target_app_ids = [created_apps_by_subfolder[resolved_root_m.subfolder_name].id]
                else:
                    target_family_ids = [fam.id]
                    target_app_ids = []
            else:
                target_family_ids = [fam.id]
                target_app_ids = []

            existing_doc = docs_by_sha.get(sha256_hash)
            if existing_doc is not None:
                added_links = _attach_links_idempotent(
                    db,
                    existing_doc.id,
                    target_family_ids,
                    target_app_ids,
                    link_role="associated",
                )
                linked_existing_out.append(
                    {
                        "document_id": existing_doc.id,
                        "title": existing_doc.title,
                        "original_filename": existing_doc.original_filename,
                        "source_relative_path": item.relative_path,
                        "added_links": added_links,
                    }
                )
                continue

            doc_type = (item.document_type or "Other").strip()[:60] or "Other"
            exclude_ai = doc_type == "Sequence Listing"
            rel_vault_path = _compute_vault_relative_path(
                db,
                doc_type,
                source_path.name,
                target_family_ids,
                target_app_ids,
                version_number=1,
            )
            target_vault_path = _resolve_vault_file_safe(str(vault_root), rel_vault_path)
            _write_vault_file_atomic(target_vault_path, raw_bytes, sha256_hash)
            written_vault_paths.append(target_vault_path)

            extraction = extract_document_text_by_ext(
                target_vault_path,
                ext,
                force_ocr=False,
                exclude_from_ai_index=exclude_ai,
                temp_dir=vault_root,
            )
            if ext == ".docx":
                docx_imported_count += 1
            elif ext == ".xlsx":
                xlsx_imported_count += 1
            elif ext in (".png", ".jpg", ".jpeg"):
                image_imported_count += 1
                if extraction["ocr_applied"]:
                    ocr_applied_count += 1
            else:
                pdf_imported_count += 1
                if extraction["ocr_applied"]:
                    ocr_applied_count += 1

            doc_title = source_path.stem.replace("_", " ").strip()[:240] or source_path.name[:240]
            new_doc = Document(
                document_type=doc_type,
                title=doc_title,
                original_filename=source_path.name[:260],
                original_source_path=str(source_path),
                vault_relative_path=rel_vault_path,
                mime_type=mime_type,
                file_size_bytes=len(raw_bytes),
                sha256_hash=sha256_hash,
                version_number=1,
                parent_document_id=None,
                is_latest_version=True,
                page_count=extraction["page_count"],
                extraction_method=extraction["extraction_method"],
                ocr_applied=extraction["ocr_applied"],
                document_date=item.document_date,
                is_confidential=True,
                exclude_from_ai_index=exclude_ai,
                extracted_text=extraction["extracted_text"],
                text_extraction_status=extraction["text_extraction_status"],
            )
            db.add(new_doc)
            db.flush()
            docs_by_sha[sha256_hash] = new_doc

            _replace_document_chunks(db, new_doc.id, extraction["chunks"])
            _attach_links_idempotent(db, new_doc.id, target_family_ids, target_app_ids, link_role="primary")

            imported_docs_out.append(
                {
                    "id": new_doc.id,
                    "title": new_doc.title,
                    "original_filename": new_doc.original_filename,
                    "original_source_path": new_doc.original_source_path,
                    "document_type": new_doc.document_type,
                    "document_date": new_doc.document_date.isoformat() if new_doc.document_date else None,
                    "mime_type": new_doc.mime_type,
                    "vault_relative_path": new_doc.vault_relative_path,
                    "sha256_hash": new_doc.sha256_hash,
                    "extraction_method": new_doc.extraction_method,
                    "ocr_applied": new_doc.ocr_applied,
                    "family_ids": target_family_ids,
                    "application_ids": target_app_ids,
                }
            )

        # STEP 4: Audit log entry for the completed batch import
        db.add(
            AuditLog(
                action="folder_import_completed",
                entity_type="patent_family",
                entity_id=str(fam.id),
                detail_json=json.dumps(
                    {
                        "family_internal_ref": fam.internal_ref,
                        "source_folder": str(root),
                        "pre_import_backup_id": backup_res["id"],
                        "pre_import_backup_archive": backup_res["archive_path"],
                        "created_application_count": len(created_apps_out),
                        "imported_document_count": len(imported_docs_out),
                        "pdf_imported_count": pdf_imported_count,
                        "docx_imported_count": docx_imported_count,
                        "xlsx_imported_count": xlsx_imported_count,
                        "image_imported_count": image_imported_count,
                        "ocr_applied_count": ocr_applied_count,
                        "linked_existing_count": len(linked_existing_out),
                        "skipped_duplicates": skipped_duplicates,
                        "skipped_unsupported": skipped_unsupported,
                        "skipped_excluded": skipped_excluded,
                    },
                    ensure_ascii=False,
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        for wp in written_vault_paths:
            wp.unlink(missing_ok=True)
        raise

    return {
        "family": {
            "id": fam.id,
            "internal_ref": fam.internal_ref,
            "title": fam.title,
        },
        "folder_path": str(root),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "backup": {
            "id": backup_res["id"],
            "archive_path": backup_res["archive_path"],
            "archive_sha256": backup_res["archive_sha256"],
            "verification_status": backup_res["verification_status"],
        },
        "created_applications": created_apps_out,
        "imported_documents": imported_docs_out,
        "linked_existing_documents": linked_existing_out,
        "counts": {
            "imported_count": len(imported_docs_out),
            "pdf_imported_count": pdf_imported_count,
            "docx_imported_count": docx_imported_count,
            "xlsx_imported_count": xlsx_imported_count,
            "image_imported_count": image_imported_count,
            "ocr_applied_count": ocr_applied_count,
            "linked_existing_count": len(linked_existing_out),
            "created_applications_count": len(created_apps_out),
            "skipped_duplicates": skipped_duplicates,
            "skipped_unsupported": skipped_unsupported,
            "skipped_excluded": skipped_excluded,
        },
        "no_financial_or_deadline_records_created": True,
    }
