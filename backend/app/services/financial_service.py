from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.documents_system import AuditLog, Document
from app.models.financials import (
    CostApproval,
    CostApprovalLineItem,
    ExchangeRate,
    Invoice,
    InvoiceLineItem,
    Payment,
    PaymentAllocation,
    Quotation,
    QuotationLineItem,
)
from app.models.parties import Attorney, LawFirm
from app.models.portfolio import Jurisdiction, PatentApplication, PatentFamily

Q4 = Decimal("0.0001")
Q2 = Decimal("0.01")


def _q4(val: Decimal | int | float | str) -> Decimal:
    return Decimal(str(val)).quantize(Q4, rounding=ROUND_HALF_UP)


def _f2(val: Decimal | int | float | None) -> float:
    if val is None:
        return 0.0
    return float(Decimal(str(val)).quantize(Q2, rounding=ROUND_HALF_UP))


def _f4(val: Decimal | int | float | None) -> float:
    if val is None:
        return 0.0
    return float(Decimal(str(val)).quantize(Q4, rounding=ROUND_HALF_UP))


def _validate_document_ref(db: Session, doc_id: int | None, field_name: str) -> Document | None:
    if doc_id is None:
        return None
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(
            status_code=404,
            detail=f"Referenced {field_name} document #{doc_id} was not found in the local Vault index.",
        )
    return doc


def _doc_brief(doc: Document | None) -> dict[str, Any] | None:
    if not doc:
        return None
    return {
        "id": doc.id,
        "title": doc.title,
        "document_type": doc.document_type,
        "original_filename": doc.original_filename,
        "sha256_hash": doc.sha256_hash,
        "version_number": doc.version_number,
        "vault_relative_path": doc.vault_relative_path,
    }


def resolve_fx_rate(
    db: Session,
    currency: str,
    as_of_date: date,
    explicit_rate: Decimal | None = None,
    explicit_date: date | None = None,
) -> tuple[Decimal, date]:
    code = currency.strip().upper()
    if code == "USD":
        return Decimal("1.000000"), explicit_date or as_of_date
    if explicit_rate is not None:
        if explicit_rate <= 0:
            raise HTTPException(status_code=400, detail="FX rate must be greater than zero.")
        return Decimal(str(explicit_rate)), explicit_date or as_of_date

    hist = (
        db.execute(
            select(ExchangeRate)
            .where(ExchangeRate.from_currency == code, ExchangeRate.effective_date <= as_of_date)
            .order_by(ExchangeRate.effective_date.desc(), ExchangeRate.id.desc())
        )
        .scalars()
        .first()
    )
    if not hist:
        hist = (
            db.execute(
                select(ExchangeRate)
                .where(ExchangeRate.from_currency == code)
                .order_by(ExchangeRate.effective_date.desc(), ExchangeRate.id.desc())
            )
            .scalars()
            .first()
        )
    if not hist:
        raise HTTPException(
            status_code=400,
            detail=f"No historical exchange rate to USD found for currency '{code}'. Please enter an explicit FX rate or add one in Exchange Rates.",
        )
    return Decimal(str(hist.rate)), explicit_date or hist.effective_date


# --- Exchange Rates ---
def list_exchange_rates(db: Session) -> list[ExchangeRate]:
    return list(
        db.execute(
            select(ExchangeRate).order_by(ExchangeRate.effective_date.desc(), ExchangeRate.id.desc())
        )
        .scalars()
        .all()
    )


def create_exchange_rate(db: Session, payload: dict[str, Any]) -> ExchangeRate:
    from_curr = payload["from_currency"].strip().upper()
    row = ExchangeRate(
        from_currency=from_curr,
        to_currency="USD",
        rate=payload["rate"],
        effective_date=payload["effective_date"],
        source=payload.get("source", "manual"),
        notes=payload.get("notes"),
    )
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            action="exchange_rate_added",
            entity_type="exchange_rate",
            entity_id=str(row.id),
            detail_json=json.dumps(
                {"from_currency": from_curr, "rate": str(row.rate), "effective_date": row.effective_date.isoformat()}
            ),
        )
    )
    db.commit()
    db.refresh(row)
    return row


# --- Quotations ---
def _serialize_quotations(db: Session, quotes: list[Quotation]) -> list[dict[str, Any]]:
    if not quotes:
        return []
    firm_map = {f.id: f for f in db.execute(select(LawFirm)).scalars().all()}
    att_map = {a.id: a for a in db.execute(select(Attorney)).scalars().all()}
    fam_map = {f.id: f for f in db.execute(select(PatentFamily)).scalars().all()}
    app_map = {a.id: a for a in db.execute(select(PatentApplication)).scalars().all()}
    doc_ids = {q.source_document_id for q in quotes if q.source_document_id}
    doc_map = (
        {d.id: d for d in db.execute(select(Document).where(Document.id.in_(doc_ids))).scalars().all()}
        if doc_ids
        else {}
    )
    q_ids = [q.id for q in quotes]
    linked_invs = (
        db.execute(select(Invoice).where(Invoice.quotation_id.in_(q_ids), Invoice.status != "cancelled"))
        .scalars()
        .all()
    )
    invs_by_q: dict[int, list[Invoice]] = {}
    for inv in linked_invs:
        if inv.quotation_id is not None:
            invs_by_q.setdefault(inv.quotation_id, []).append(inv)

    out: list[dict[str, Any]] = []
    for q in quotes:
        firm = firm_map.get(q.law_firm_id)
        att = att_map.get(q.attorney_id) if q.attorney_id else None
        fam = fam_map.get(q.family_id) if q.family_id else None
        app = app_map.get(q.application_id) if q.application_id else None
        src_doc = doc_map.get(q.source_document_id) if q.source_document_id else None

        items_out = []
        for li in q.line_items:
            li_app = app_map.get(li.application_id) if li.application_id else None
            li_fam = fam_map.get(li_app.family_id) if li_app else None
            items_out.append(
                {
                    "id": li.id,
                    "application_id": li.application_id,
                    "application_number": li_app.application_number if li_app else None,
                    "jurisdiction_code": li_app.jurisdiction_code if li_app else None,
                    "family_internal_ref": li_fam.internal_ref if li_fam else None,
                    "fee_category": li.fee_category,
                    "description": li.description,
                    "amount_original": _f2(li.amount_original),
                    "amount_usd": _f2(li.amount_usd),
                    "is_estimate": li.is_estimate,
                }
            )

        q_invs = invs_by_q.get(q.id, [])
        invoiced_usd_sum = sum((Decimal(str(i.total_usd)) for i in q_invs), Decimal("0"))
        quote_usd = Decimal(str(q.total_usd))

        out.append(
            {
                "id": q.id,
                "law_firm_id": q.law_firm_id,
                "law_firm_name": firm.name if firm else None,
                "attorney_id": q.attorney_id,
                "attorney_name": att.full_name if att else None,
                "family_id": q.family_id,
                "family_internal_ref": fam.internal_ref if fam else None,
                "application_id": q.application_id,
                "application_number": app.application_number if app else None,
                "jurisdiction_code": q.jurisdiction_code,
                "stage": q.stage,
                "quote_reference": q.quote_reference,
                "quote_date": q.quote_date.isoformat(),
                "valid_until": q.valid_until.isoformat() if q.valid_until else None,
                "currency": q.currency,
                "fx_rate_to_usd": float(q.fx_rate_to_usd),
                "fx_rate_date": q.fx_rate_date.isoformat(),
                "total_original": _f2(q.total_original),
                "total_usd": _f2(q.total_usd),
                "status": q.status,
                "source_document_id": q.source_document_id,
                "source_document": _doc_brief(src_doc),
                "notes": q.notes,
                "line_items": items_out,
                "linked_invoices": [
                    {
                        "id": i.id,
                        "invoice_number": i.invoice_number,
                        "invoice_date": i.invoice_date.isoformat(),
                        "currency": i.currency,
                        "total_original": _f2(i.total_original),
                        "total_usd": _f2(i.total_usd),
                        "status": i.status,
                    }
                    for i in q_invs
                ],
                "invoiced_total_usd": _f2(invoiced_usd_sum) if q_invs else None,
                "quote_vs_invoiced_variance_usd": _f2(invoiced_usd_sum - quote_usd) if q_invs else None,
            }
        )
    return out


def list_quotations(db: Session) -> list[dict[str, Any]]:
    quotes = list(
        db.execute(select(Quotation).order_by(Quotation.quote_date.desc(), Quotation.id.desc())).scalars().all()
    )
    return _serialize_quotations(db, quotes)


def create_quotation(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    if not db.get(LawFirm, payload["law_firm_id"]):
        raise HTTPException(status_code=404, detail=f"Law firm {payload['law_firm_id']} not found.")
    if payload.get("attorney_id") and not db.get(Attorney, payload["attorney_id"]):
        raise HTTPException(status_code=404, detail=f"Attorney {payload['attorney_id']} not found.")
    if not db.get(Jurisdiction, payload["jurisdiction_code"]):
        raise HTTPException(status_code=404, detail=f"Jurisdiction {payload['jurisdiction_code']} not found.")
    _validate_document_ref(db, payload.get("source_document_id"), "quotation")

    fam_id = payload.get("family_id")
    app_id = payload.get("application_id")
    if app_id is not None:
        app = db.get(PatentApplication, app_id)
        if not app or app.deleted_at is not None:
            raise HTTPException(status_code=404, detail=f"Application {app_id} not found.")
        if fam_id is None:
            fam_id = app.family_id
    if fam_id is not None and not db.get(PatentFamily, fam_id):
        raise HTTPException(status_code=404, detail=f"Family {fam_id} not found.")

    curr = payload["currency"].strip().upper()
    fx_rate, fx_date = resolve_fx_rate(
        db, curr, payload["quote_date"], payload.get("fx_rate_to_usd"), payload.get("fx_rate_date")
    )

    total_orig = Decimal("0")
    total_usd = Decimal("0")
    line_objs: list[QuotationLineItem] = []
    for li in payload["line_items"]:
        li_app_id = li.get("application_id") or app_id
        if li_app_id is not None:
            li_app = db.get(PatentApplication, li_app_id)
            if not li_app or li_app.deleted_at is not None:
                raise HTTPException(status_code=404, detail=f"Application {li_app_id} not found.")
            if fam_id is None:
                fam_id = li_app.family_id
        amt_orig = _q4(li["amount_original"])
        amt_usd = _q4(amt_orig * fx_rate)
        total_orig += amt_orig
        total_usd += amt_usd
        line_objs.append(
            QuotationLineItem(
                application_id=li_app_id,
                fee_category=li["fee_category"],
                description=li["description"],
                amount_original=amt_orig,
                amount_usd=amt_usd,
                is_estimate=bool(li.get("is_estimate", True)),
            )
        )

    q = Quotation(
        law_firm_id=payload["law_firm_id"],
        attorney_id=payload.get("attorney_id"),
        family_id=fam_id,
        application_id=app_id,
        jurisdiction_code=payload["jurisdiction_code"],
        stage=payload["stage"],
        quote_reference=payload.get("quote_reference"),
        quote_date=payload["quote_date"],
        valid_until=payload.get("valid_until"),
        currency=curr,
        fx_rate_to_usd=fx_rate,
        fx_rate_date=fx_date,
        total_original=_q4(total_orig),
        total_usd=_q4(total_usd),
        status=payload.get("status", "received"),
        source_document_id=payload.get("source_document_id"),
        notes=payload.get("notes"),
        line_items=line_objs,
    )
    db.add(q)
    db.flush()
    db.add(
        AuditLog(
            action="quotation_created",
            entity_type="quotation",
            entity_id=str(q.id),
            detail_json=json.dumps(
                {
                    "quote_reference": q.quote_reference,
                    "currency": q.currency,
                    "total_original": str(q.total_original),
                    "total_usd": str(q.total_usd),
                    "source_document_id": q.source_document_id,
                }
            ),
        )
    )
    db.commit()
    db.refresh(q)
    return _serialize_quotations(db, [q])[0]


def update_quotation(db: Session, quotation_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    q = db.get(Quotation, quotation_id)
    if not q:
        raise HTTPException(status_code=404, detail=f"Quotation {quotation_id} not found.")
    if "source_document_id" in updates:
        _validate_document_ref(db, updates["source_document_id"], "quotation")
    for k in ("status", "source_document_id", "valid_until", "notes"):
        if k in updates:
            setattr(q, k, updates[k])
    db.commit()
    db.refresh(q)
    return _serialize_quotations(db, [q])[0]


# --- Cost Approvals ---
def _serialize_approvals(db: Session, approvals: list[CostApproval]) -> list[dict[str, Any]]:
    if not approvals:
        return []
    firm_map = {f.id: f for f in db.execute(select(LawFirm)).scalars().all()}
    att_map = {a.id: a for a in db.execute(select(Attorney)).scalars().all()}
    fam_map = {f.id: f for f in db.execute(select(PatentFamily)).scalars().all()}
    app_map = {a.id: a for a in db.execute(select(PatentApplication)).scalars().all()}
    q_ids = {ca.quotation_id for ca in approvals if ca.quotation_id}
    q_map = (
        {q.id: q for q in db.execute(select(Quotation).where(Quotation.id.in_(q_ids))).scalars().all()}
        if q_ids
        else {}
    )
    doc_ids = {ca.source_document_id for ca in approvals if ca.source_document_id}
    doc_map = (
        {d.id: d for d in db.execute(select(Document).where(Document.id.in_(doc_ids))).scalars().all()}
        if doc_ids
        else {}
    )

    out: list[dict[str, Any]] = []
    for ca in approvals:
        firm = firm_map.get(ca.law_firm_id)
        att = att_map.get(ca.attorney_id) if ca.attorney_id else None
        fam = fam_map.get(ca.family_id) if ca.family_id else None
        q = q_map.get(ca.quotation_id) if ca.quotation_id else None
        doc = doc_map.get(ca.source_document_id) if ca.source_document_id else None

        items_out = []
        for li in ca.line_items:
            li_app = app_map.get(li.application_id) if li.application_id else None
            items_out.append(
                {
                    "id": li.id,
                    "quotation_line_item_id": li.quotation_line_item_id,
                    "application_id": li.application_id,
                    "application_number": li_app.application_number if li_app else None,
                    "jurisdiction_code": li_app.jurisdiction_code if li_app else None,
                    "fee_category": li.fee_category,
                    "stage": li.stage,
                    "description": li.description,
                    "approved_amount_original": _f2(li.approved_amount_original),
                    "approved_amount_usd": _f2(li.approved_amount_usd),
                }
            )

        out.append(
            {
                "id": ca.id,
                "quotation_id": ca.quotation_id,
                "quotation_reference": q.quote_reference if q else None,
                "law_firm_id": ca.law_firm_id,
                "law_firm_name": firm.name if firm else None,
                "attorney_id": ca.attorney_id,
                "attorney_name": att.full_name if att else None,
                "family_id": ca.family_id,
                "family_internal_ref": fam.internal_ref if fam else None,
                "approval_date": ca.approval_date.isoformat(),
                "description": ca.description,
                "currency": ca.currency,
                "fx_rate_to_usd": float(ca.fx_rate_to_usd),
                "approved_total_original": _f2(ca.approved_total_original),
                "approved_total_usd": _f2(ca.approved_total_usd),
                "status": ca.status,
                "source_document_id": ca.source_document_id,
                "source_document": _doc_brief(doc),
                "notes": ca.notes,
                "line_items": items_out,
            }
        )
    return out


def list_cost_approvals(db: Session) -> list[dict[str, Any]]:
    rows = list(
        db.execute(select(CostApproval).order_by(CostApproval.approval_date.desc(), CostApproval.id.desc()))
        .scalars()
        .all()
    )
    return _serialize_approvals(db, rows)


def create_cost_approval(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    if not db.get(LawFirm, payload["law_firm_id"]):
        raise HTTPException(status_code=404, detail=f"Law firm {payload['law_firm_id']} not found.")
    if payload.get("attorney_id") and not db.get(Attorney, payload["attorney_id"]):
        raise HTTPException(status_code=404, detail=f"Attorney {payload['attorney_id']} not found.")
    _validate_document_ref(db, payload.get("source_document_id"), "approval")

    quotation: Quotation | None = None
    if payload.get("quotation_id") is not None:
        quotation = db.get(Quotation, payload["quotation_id"])
        if not quotation:
            raise HTTPException(status_code=404, detail=f"Quotation {payload['quotation_id']} not found.")

    fam_id = payload.get("family_id") or (quotation.family_id if quotation else None)
    curr = payload["currency"].strip().upper()
    fx_rate, _ = resolve_fx_rate(db, curr, payload["approval_date"], payload.get("fx_rate_to_usd"))

    total_orig = Decimal("0")
    total_usd = Decimal("0")
    line_objs: list[CostApprovalLineItem] = []
    for li in payload["line_items"]:
        li_app_id = li.get("application_id")
        if li_app_id is not None:
            li_app = db.get(PatentApplication, li_app_id)
            if not li_app or li_app.deleted_at is not None:
                raise HTTPException(status_code=404, detail=f"Application {li_app_id} not found.")
            if fam_id is None:
                fam_id = li_app.family_id
        amt_orig = _q4(li["approved_amount_original"])
        amt_usd = _q4(amt_orig * fx_rate)
        total_orig += amt_orig
        total_usd += amt_usd
        line_objs.append(
            CostApprovalLineItem(
                quotation_line_item_id=li.get("quotation_line_item_id"),
                application_id=li_app_id,
                fee_category=li["fee_category"],
                stage=li["stage"],
                description=li["description"],
                approved_amount_original=amt_orig,
                approved_amount_usd=amt_usd,
            )
        )

    ca = CostApproval(
        quotation_id=quotation.id if quotation else None,
        law_firm_id=payload["law_firm_id"],
        attorney_id=payload.get("attorney_id") or (quotation.attorney_id if quotation else None),
        family_id=fam_id,
        approval_date=payload["approval_date"],
        description=payload["description"],
        currency=curr,
        fx_rate_to_usd=fx_rate,
        approved_total_original=_q4(total_orig),
        approved_total_usd=_q4(total_usd),
        status=payload.get("status", "approved"),
        source_document_id=payload.get("source_document_id") or (quotation.source_document_id if quotation else None),
        notes=payload.get("notes"),
        line_items=line_objs,
    )
    db.add(ca)
    if quotation and payload.get("mark_quotation_selected", True) and quotation.status in ("received", "under_review"):
        quotation.status = "selected"
    db.flush()
    db.add(
        AuditLog(
            action="cost_approval_created",
            entity_type="cost_approval",
            entity_id=str(ca.id),
            detail_json=json.dumps(
                {
                    "quotation_id": ca.quotation_id,
                    "approved_total_original": str(ca.approved_total_original),
                    "approved_total_usd": str(ca.approved_total_usd),
                }
            ),
        )
    )
    db.commit()
    db.refresh(ca)
    return _serialize_approvals(db, [ca])[0]


def update_cost_approval(db: Session, approval_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    ca = db.get(CostApproval, approval_id)
    if not ca:
        raise HTTPException(status_code=404, detail=f"Cost approval {approval_id} not found.")
    if "source_document_id" in updates:
        _validate_document_ref(db, updates["source_document_id"], "approval")
    for k in ("status", "source_document_id", "notes"):
        if k in updates:
            setattr(ca, k, updates[k])
    db.commit()
    db.refresh(ca)
    return _serialize_approvals(db, [ca])[0]


# --- Invoices & Multi-App Allocations ---
def _invoice_paid_maps(db: Session, invoice_ids: list[int]) -> tuple[dict[int, Decimal], dict[int, Decimal], dict[int, list[dict[str, Any]]]]:
    if not invoice_ids:
        return {}, {}, {}
    rows = db.execute(
        select(PaymentAllocation, Payment)
        .join(Payment, PaymentAllocation.payment_id == Payment.id)
        .where(PaymentAllocation.invoice_id.in_(invoice_ids))
        .order_by(Payment.payment_date.asc(), Payment.id.asc())
    ).all()
    paid_orig: dict[int, Decimal] = {}
    paid_usd: dict[int, Decimal] = {}
    alloc_list: dict[int, list[dict[str, Any]]] = {}
    for pa, pay in rows:
        paid_orig[pa.invoice_id] = paid_orig.get(pa.invoice_id, Decimal("0")) + Decimal(str(pa.allocated_original))
        paid_usd[pa.invoice_id] = paid_usd.get(pa.invoice_id, Decimal("0")) + Decimal(str(pa.allocated_usd))
        alloc_list.setdefault(pa.invoice_id, []).append(
            {
                "payment_id": pay.id,
                "payment_date": pay.payment_date.isoformat(),
                "currency_paid": pay.currency_paid,
                "allocated_original": _f2(pa.allocated_original),
                "allocated_usd": _f2(pa.allocated_usd),
                "reference_number": pay.reference_number,
            }
        )
    return paid_orig, paid_usd, alloc_list


def _serialize_invoices(db: Session, invoices: list[Invoice]) -> list[dict[str, Any]]:
    if not invoices:
        return []
    firm_map = {f.id: f for f in db.execute(select(LawFirm)).scalars().all()}
    att_map = {a.id: a for a in db.execute(select(Attorney)).scalars().all()}
    fam_map = {f.id: f for f in db.execute(select(PatentFamily)).scalars().all()}
    app_map = {a.id: a for a in db.execute(select(PatentApplication)).scalars().all()}

    q_ids = {i.quotation_id for i in invoices if i.quotation_id}
    q_map = (
        {q.id: q for q in db.execute(select(Quotation).where(Quotation.id.in_(q_ids))).scalars().all()}
        if q_ids
        else {}
    )
    ca_ids = {i.cost_approval_id for i in invoices if i.cost_approval_id}
    ca_map = (
        {ca.id: ca for ca in db.execute(select(CostApproval).where(CostApproval.id.in_(ca_ids))).scalars().all()}
        if ca_ids
        else {}
    )
    doc_ids = {i.source_document_id for i in invoices if i.source_document_id}
    doc_map = (
        {d.id: d for d in db.execute(select(Document).where(Document.id.in_(doc_ids))).scalars().all()}
        if doc_ids
        else {}
    )

    paid_orig_map, paid_usd_map, pay_list_map = _invoice_paid_maps(db, [i.id for i in invoices])

    out: list[dict[str, Any]] = []
    for inv in invoices:
        firm = firm_map.get(inv.law_firm_id)
        q = q_map.get(inv.quotation_id) if inv.quotation_id else None
        ca = ca_map.get(inv.cost_approval_id) if inv.cost_approval_id else None
        eff_att_id = inv.attorney_id or (q.attorney_id if q else None) or (ca.attorney_id if ca else None)
        att = att_map.get(eff_att_id) if eff_att_id else None
        doc = doc_map.get(inv.source_document_id) if inv.source_document_id else None

        total_orig = Decimal(str(inv.total_original))
        total_usd = Decimal(str(inv.total_usd))
        paid_orig = paid_orig_map.get(inv.id, Decimal("0"))
        paid_usd = paid_usd_map.get(inv.id, Decimal("0"))
        outstanding_orig = max(Decimal("0"), total_orig - paid_orig)
        outstanding_usd = _q4(outstanding_orig * Decimal(str(inv.fx_rate_to_usd)))

        line_items_out = []
        distinct_apps: list[str] = []
        for li in inv.line_items:
            li_app = app_map.get(li.application_id) if li.application_id else None
            li_fam_id = li.family_id or (li_app.family_id if li_app else None)
            li_fam = fam_map.get(li_fam_id) if li_fam_id else None
            if li_app:
                lbl = f"[{li_app.jurisdiction_code}] {li_app.application_number or f'#{li_app.id}'}"
                if lbl not in distinct_apps:
                    distinct_apps.append(lbl)
            line_items_out.append(
                {
                    "id": li.id,
                    "application_id": li.application_id,
                    "application_number": li_app.application_number if li_app else None,
                    "jurisdiction_code": li_app.jurisdiction_code if li_app else None,
                    "family_id": li_fam_id,
                    "family_internal_ref": li_fam.internal_ref if li_fam else None,
                    "cost_approval_line_item_id": li.cost_approval_line_item_id,
                    "fee_category": li.fee_category,
                    "stage": li.stage,
                    "description": li.description,
                    "amount_original": _f2(li.amount_original),
                    "amount_usd": _f2(li.amount_usd),
                }
            )

        quotation_summary = None
        if q:
            q_orig = Decimal(str(q.total_original))
            q_usd = Decimal(str(q.total_usd))
            quotation_summary = {
                "id": q.id,
                "quote_reference": q.quote_reference,
                "quote_date": q.quote_date.isoformat(),
                "currency": q.currency,
                "total_original": _f2(q_orig),
                "total_usd": _f2(q_usd),
                "variance_original": _f2(total_orig - q_orig) if q.currency == inv.currency else None,
                "variance_usd": _f2(total_usd - q_usd),
            }

        out.append(
            {
                "id": inv.id,
                "law_firm_id": inv.law_firm_id,
                "law_firm_name": firm.name if firm else None,
                "attorney_id": eff_att_id,
                "attorney_name": att.full_name if att else None,
                "quotation_id": inv.quotation_id,
                "cost_approval_id": inv.cost_approval_id,
                "invoice_number": inv.invoice_number,
                "invoice_date": inv.invoice_date.isoformat(),
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "currency": inv.currency,
                "fx_rate_to_usd": float(inv.fx_rate_to_usd),
                "fx_rate_date": inv.fx_rate_date.isoformat(),
                "subtotal_original": _f2(inv.subtotal_original),
                "tax_original": _f2(inv.tax_original),
                "total_original": _f2(total_orig),
                "total_usd": _f2(total_usd),
                "paid_original": _f2(paid_orig),
                "paid_usd": _f2(paid_usd),
                "outstanding_original": _f2(outstanding_orig),
                "outstanding_usd": _f2(outstanding_usd),
                "status": inv.status,
                "source_document_id": inv.source_document_id,
                "source_document": _doc_brief(doc),
                "notes": inv.notes,
                "allocated_applications_summary": distinct_apps,
                "line_items": line_items_out,
                "payments": pay_list_map.get(inv.id, []),
                "quotation_summary": quotation_summary,
            }
        )
    return out


def list_invoices(db: Session) -> list[dict[str, Any]]:
    rows = list(
        db.execute(select(Invoice).order_by(Invoice.invoice_date.desc(), Invoice.id.desc())).scalars().all()
    )
    return _serialize_invoices(db, rows)


def create_invoice(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    if not db.get(LawFirm, payload["law_firm_id"]):
        raise HTTPException(status_code=404, detail=f"Law firm {payload['law_firm_id']} not found.")
    if payload.get("attorney_id") and not db.get(Attorney, payload["attorney_id"]):
        raise HTTPException(status_code=404, detail=f"Attorney {payload['attorney_id']} not found.")
    quotation = None
    if payload.get("quotation_id") is not None:
        quotation = db.get(Quotation, payload["quotation_id"])
        if not quotation:
            raise HTTPException(status_code=404, detail=f"Quotation {payload['quotation_id']} not found.")
    ca = None
    if payload.get("cost_approval_id") is not None:
        ca = db.get(CostApproval, payload["cost_approval_id"])
        if not ca:
            raise HTTPException(status_code=404, detail=f"Cost approval {payload['cost_approval_id']} not found.")
        if quotation is None and ca.quotation_id:
            quotation = db.get(Quotation, ca.quotation_id)

    _validate_document_ref(db, payload.get("source_document_id"), "invoice")

    curr = payload["currency"].strip().upper()
    fx_rate, fx_date = resolve_fx_rate(
        db, curr, payload["invoice_date"], payload.get("fx_rate_to_usd"), payload.get("fx_rate_date")
    )

    subtotal_orig = Decimal("0")
    line_objs: list[InvoiceLineItem] = []
    for li in payload["line_items"]:
        li_app_id = li.get("application_id")
        li_fam_id = li.get("family_id")
        if li_app_id is not None:
            li_app = db.get(PatentApplication, li_app_id)
            if not li_app or li_app.deleted_at is not None:
                raise HTTPException(status_code=404, detail=f"Application {li_app_id} not found.")
            if li_fam_id is None:
                li_fam_id = li_app.family_id
        elif li_fam_id is not None and not db.get(PatentFamily, li_fam_id):
            raise HTTPException(status_code=404, detail=f"Family {li_fam_id} not found.")

        amt_orig = _q4(li["amount_original"])
        amt_usd = _q4(amt_orig * fx_rate)
        subtotal_orig += amt_orig
        line_objs.append(
            InvoiceLineItem(
                application_id=li_app_id,
                family_id=li_fam_id,
                cost_approval_line_item_id=li.get("cost_approval_line_item_id"),
                fee_category=li["fee_category"],
                stage=li["stage"],
                description=li["description"],
                amount_original=amt_orig,
                amount_usd=amt_usd,
            )
        )

    tax_orig = _q4(payload.get("tax_original") or Decimal("0"))
    total_orig = _q4(subtotal_orig + tax_orig)
    total_usd = _q4(total_orig * fx_rate)

    inv = Invoice(
        law_firm_id=payload["law_firm_id"],
        attorney_id=payload.get("attorney_id") or (ca.attorney_id if ca else None) or (quotation.attorney_id if quotation else None),
        quotation_id=quotation.id if quotation else None,
        cost_approval_id=ca.id if ca else None,
        invoice_number=payload["invoice_number"],
        invoice_date=payload["invoice_date"],
        due_date=payload.get("due_date"),
        currency=curr,
        fx_rate_to_usd=fx_rate,
        fx_rate_date=fx_date,
        subtotal_original=_q4(subtotal_orig),
        tax_original=tax_orig,
        total_original=total_orig,
        total_usd=total_usd,
        status="received",
        source_document_id=payload.get("source_document_id"),
        notes=payload.get("notes"),
        line_items=line_objs,
    )
    db.add(inv)
    if ca and ca.status == "approved":
        ca.status = "fully_invoiced" if total_orig >= Decimal(str(ca.approved_total_original)) else "partially_invoiced"

    db.flush()
    db.add(
        AuditLog(
            action="invoice_created",
            entity_type="invoice",
            entity_id=str(inv.id),
            detail_json=json.dumps(
                {
                    "invoice_number": inv.invoice_number,
                    "currency": inv.currency,
                    "total_original": str(inv.total_original),
                    "total_usd": str(inv.total_usd),
                    "quotation_id": inv.quotation_id,
                    "line_count": len(line_objs),
                    "source_document_id": inv.source_document_id,
                }
            ),
        )
    )
    db.commit()
    db.refresh(inv)
    return _serialize_invoices(db, [inv])[0]


def update_invoice(db: Session, invoice_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found.")
    if "source_document_id" in updates:
        _validate_document_ref(db, updates["source_document_id"], "invoice")
    if "attorney_id" in updates and updates["attorney_id"] is not None:
        if not db.get(Attorney, updates["attorney_id"]):
            raise HTTPException(status_code=404, detail=f"Attorney {updates['attorney_id']} not found.")
    for k in ("due_date", "source_document_id", "attorney_id", "quotation_id", "cost_approval_id", "status", "notes"):
        if k in updates:
            setattr(inv, k, updates[k])
    db.commit()
    db.refresh(inv)
    return _serialize_invoices(db, [inv])[0]


# --- Payments ---
def _serialize_payments(db: Session, payments: list[Payment]) -> list[dict[str, Any]]:
    if not payments:
        return []
    inv_map = {i.id: i for i in db.execute(select(Invoice)).scalars().all()}
    firm_map = {f.id: f for f in db.execute(select(LawFirm)).scalars().all()}
    doc_ids = {p.receipt_document_id for p in payments if p.receipt_document_id}
    doc_map = (
        {d.id: d for d in db.execute(select(Document).where(Document.id.in_(doc_ids))).scalars().all()}
        if doc_ids
        else {}
    )
    out: list[dict[str, Any]] = []
    for p in payments:
        doc = doc_map.get(p.receipt_document_id) if p.receipt_document_id else None
        allocs = []
        for pa in p.allocations:
            inv = inv_map.get(pa.invoice_id)
            firm = firm_map.get(inv.law_firm_id) if inv else None
            allocs.append(
                {
                    "id": pa.id,
                    "invoice_id": pa.invoice_id,
                    "invoice_number": inv.invoice_number if inv else f"#{pa.invoice_id}",
                    "invoice_currency": inv.currency if inv else None,
                    "law_firm_name": firm.name if firm else None,
                    "allocated_original": _f2(pa.allocated_original),
                    "allocated_usd": _f2(pa.allocated_usd),
                }
            )
        out.append(
            {
                "id": p.id,
                "payment_date": p.payment_date.isoformat(),
                "payment_method": p.payment_method,
                "currency_paid": p.currency_paid,
                "amount_paid_original": _f2(p.amount_paid_original),
                "actual_fx_rate_to_usd": float(p.actual_fx_rate_to_usd),
                "bank_fee_usd": _f2(p.bank_fee_usd),
                "total_settled_usd": _f2(p.total_settled_usd),
                "reference_number": p.reference_number,
                "receipt_document_id": p.receipt_document_id,
                "receipt_document": _doc_brief(doc),
                "notes": p.notes,
                "allocations": allocs,
            }
        )
    return out


def list_payments(db: Session) -> list[dict[str, Any]]:
    rows = list(
        db.execute(select(Payment).order_by(Payment.payment_date.desc(), Payment.id.desc())).scalars().all()
    )
    return _serialize_payments(db, rows)


def create_payment(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    _validate_document_ref(db, payload.get("receipt_document_id"), "payment receipt")
    curr = payload["currency_paid"].strip().upper()
    actual_fx, _ = resolve_fx_rate(db, curr, payload["payment_date"], payload.get("actual_fx_rate_to_usd"))

    amt_paid_orig = _q4(payload["amount_paid_original"])
    bank_fee_usd = _q4(payload.get("bank_fee_usd") or Decimal("0"))
    allocs_in = payload["allocations"]

    alloc_sum_orig = sum((_q4(a["allocated_original"]) for a in allocs_in), Decimal("0"))
    if alloc_sum_orig > amt_paid_orig + Decimal("0.005"):
        raise HTTPException(
            status_code=400,
            detail=f"Sum of invoice allocations ({alloc_sum_orig}) exceeds payment amount ({amt_paid_orig}).",
        )

    inv_ids = [a["invoice_id"] for a in allocs_in]
    paid_orig_map, _, _ = _invoice_paid_maps(db, inv_ids)

    alloc_objs: list[PaymentAllocation] = []
    inv_updates: list[tuple[Invoice, Decimal]] = []
    for a in allocs_in:
        inv = db.get(Invoice, a["invoice_id"])
        if not inv:
            raise HTTPException(status_code=404, detail=f"Invoice {a['invoice_id']} not found.")
        if inv.status == "cancelled":
            raise HTTPException(status_code=400, detail=f"Invoice {inv.invoice_number} is cancelled.")
        alloc_orig = _q4(a["allocated_original"])
        already_paid = paid_orig_map.get(inv.id, Decimal("0"))
        outstanding = max(Decimal("0"), Decimal(str(inv.total_original)) - already_paid)
        if alloc_orig > outstanding + Decimal("0.005"):
            raise HTTPException(
                status_code=400,
                detail=f"Allocation ({alloc_orig} {inv.currency}) exceeds remaining balance ({outstanding} {inv.currency}) on invoice {inv.invoice_number}.",
            )
        alloc_usd = _q4(alloc_orig * actual_fx)
        alloc_objs.append(
            PaymentAllocation(
                invoice_id=inv.id,
                allocated_original=alloc_orig,
                allocated_usd=alloc_usd,
            )
        )
        paid_orig_map[inv.id] = already_paid + alloc_orig
        inv_updates.append((inv, paid_orig_map[inv.id]))

    total_settled_usd = _q4(amt_paid_orig * actual_fx + bank_fee_usd)
    pay = Payment(
        payment_date=payload["payment_date"],
        payment_method=payload["payment_method"],
        currency_paid=curr,
        amount_paid_original=amt_paid_orig,
        actual_fx_rate_to_usd=actual_fx,
        bank_fee_usd=bank_fee_usd,
        total_settled_usd=total_settled_usd,
        reference_number=payload.get("reference_number"),
        receipt_document_id=payload.get("receipt_document_id"),
        notes=payload.get("notes"),
        allocations=alloc_objs,
    )
    db.add(pay)

    for inv, new_paid_orig in inv_updates:
        if new_paid_orig >= Decimal(str(inv.total_original)) - Decimal("0.005"):
            inv.status = "paid"
        elif new_paid_orig > Decimal("0"):
            inv.status = "partially_paid"

    db.flush()
    db.add(
        AuditLog(
            action="payment_recorded",
            entity_type="payment",
            entity_id=str(pay.id),
            detail_json=json.dumps(
                {
                    "currency_paid": pay.currency_paid,
                    "amount_paid_original": str(pay.amount_paid_original),
                    "total_settled_usd": str(pay.total_settled_usd),
                    "invoice_ids": inv_ids,
                }
            ),
        )
    )
    db.commit()
    db.refresh(pay)
    return _serialize_payments(db, [pay])[0]


# --- USD Expenditure Reports ---
def generate_expenditure_reports(
    db: Session,
    financial_year: int | None = None,
    family_id: int | None = None,
    jurisdiction_code: str | None = None,
    law_firm_id: int | None = None,
    attorney_id: int | None = None,
) -> dict[str, Any]:
    firm_map = {f.id: f for f in db.execute(select(LawFirm)).scalars().all()}
    att_map = {a.id: a for a in db.execute(select(Attorney)).scalars().all()}
    fam_map = {f.id: f for f in db.execute(select(PatentFamily)).scalars().all()}
    app_map = {a.id: a for a in db.execute(select(PatentApplication)).scalars().all()}
    jur_map = {j.code: j for j in db.execute(select(Jurisdiction)).scalars().all()}

    quotes = db.execute(select(Quotation)).scalars().all()
    q_map = {q.id: q for q in quotes}
    approvals = db.execute(select(CostApproval)).scalars().all()
    ca_map = {ca.id: ca for ca in approvals}
    invoices = db.execute(select(Invoice).where(Invoice.status != "cancelled")).scalars().all()
    payments = db.execute(select(Payment)).scalars().all()
    paid_orig_map, paid_usd_map, _ = _invoice_paid_maps(db, [i.id for i in invoices])

    available_years = sorted(
        {i.invoice_date.year for i in invoices} | {q.quote_date.year for q in quotes},
        reverse=True,
    )

    by_family_acc: dict[str, dict[str, Any]] = {}
    by_app_acc: dict[str, dict[str, Any]] = {}
    by_jur_acc: dict[str, dict[str, Any]] = {}
    by_firm_acc: dict[int, dict[str, Any]] = {}
    by_att_acc: dict[str, dict[str, Any]] = {}
    by_year_acc: dict[int, dict[str, Any]] = {}

    def _bump(
        bucket: dict[Any, dict[str, Any]],
        key: Any,
        defaults: dict[str, Any],
        inv_usd: Decimal = Decimal("0"),
        paid_usd: Decimal = Decimal("0"),
        out_usd: Decimal = Decimal("0"),
        quote_usd: Decimal = Decimal("0"),
        invoice_id: int | None = None,
    ) -> None:
        if key not in bucket:
            bucket[key] = {
                **defaults,
                "invoiced_usd": Decimal("0"),
                "paid_usd": Decimal("0"),
                "outstanding_usd": Decimal("0"),
                "quoted_usd": Decimal("0"),
                "_inv_ids": set(),
            }
        rec = bucket[key]
        rec["invoiced_usd"] += inv_usd
        rec["paid_usd"] += paid_usd
        rec["outstanding_usd"] += out_usd
        rec["quoted_usd"] += quote_usd
        if invoice_id is not None:
            rec["_inv_ids"].add(invoice_id)

    total_invoiced_usd = Decimal("0")
    total_outstanding_usd = Decimal("0")
    total_paid_invoice_usd = Decimal("0")
    matched_invoice_ids: set[int] = set()
    open_count = 0
    partial_count = 0
    paid_count = 0

    for inv in invoices:
        if financial_year is not None and inv.invoice_date.year != financial_year:
            continue
        if law_firm_id is not None and inv.law_firm_id != law_firm_id:
            continue

        q = q_map.get(inv.quotation_id) if inv.quotation_id else None
        ca = ca_map.get(inv.cost_approval_id) if inv.cost_approval_id else None
        eff_att_id = inv.attorney_id or (q.attorney_id if q else None) or (ca.attorney_id if ca else None)
        if attorney_id is not None and eff_att_id != attorney_id:
            continue

        inv_total_orig = Decimal(str(inv.total_original))
        inv_sub_orig = Decimal(str(inv.subtotal_original))
        inv_total_usd = Decimal(str(inv.total_usd))
        inv_paid_orig = paid_orig_map.get(inv.id, Decimal("0"))
        inv_paid_usd = paid_usd_map.get(inv.id, Decimal("0"))
        inv_out_orig = max(Decimal("0"), inv_total_orig - inv_paid_orig)
        inv_out_usd = inv_out_orig * Decimal(str(inv.fx_rate_to_usd))

        tax_mult = (inv_total_orig / inv_sub_orig) if inv_sub_orig > 0 else Decimal("1")
        inv_matched_usd = Decimal("0")

        for li in inv.line_items:
            li_app = app_map.get(li.application_id) if li.application_id else None
            li_fam_id = li.family_id or (li_app.family_id if li_app else None)
            li_jur = li_app.jurisdiction_code if li_app else (q.jurisdiction_code if q else "UNASSIGNED")

            if family_id is not None and li_fam_id != family_id:
                continue
            if jurisdiction_code is not None and li_jur != jurisdiction_code:
                continue

            matched_invoice_ids.add(inv.id)
            line_share_invoiced = Decimal(str(li.amount_usd)) * tax_mult
            line_share_ratio = (line_share_invoiced / inv_total_usd) if inv_total_usd > 0 else Decimal("0")
            line_paid_usd = inv_paid_usd * line_share_ratio
            line_out_usd = inv_out_usd * line_share_ratio
            inv_matched_usd += line_share_invoiced

            total_invoiced_usd += line_share_invoiced
            total_paid_invoice_usd += line_paid_usd
            total_outstanding_usd += line_out_usd

            fam_obj = fam_map.get(li_fam_id) if li_fam_id else None
            fam_key = str(li_fam_id or "unassigned")
            _bump(
                by_family_acc,
                fam_key,
                {
                    "family_id": li_fam_id,
                    "family_internal_ref": fam_obj.internal_ref if fam_obj else "Unassigned",
                    "family_title": fam_obj.short_name or fam_obj.title if fam_obj else "General Portfolio",
                },
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

            app_key = str(li.application_id or "unassigned")
            _bump(
                by_app_acc,
                app_key,
                {
                    "application_id": li.application_id,
                    "application_number": li_app.application_number if li_app else "General / Portfolio",
                    "jurisdiction_code": li_jur,
                    "family_id": li_fam_id,
                    "family_internal_ref": fam_obj.internal_ref if fam_obj else "—",
                },
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

            jur_obj = jur_map.get(li_jur)
            _bump(
                by_jur_acc,
                li_jur,
                {
                    "jurisdiction_code": li_jur,
                    "jurisdiction_name": jur_obj.name if jur_obj else li_jur,
                },
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

            firm_obj = firm_map.get(inv.law_firm_id)
            _bump(
                by_firm_acc,
                inv.law_firm_id,
                {
                    "law_firm_id": inv.law_firm_id,
                    "law_firm_name": firm_obj.name if firm_obj else f"Firm #{inv.law_firm_id}",
                },
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

            att_obj = att_map.get(eff_att_id) if eff_att_id else None
            att_key = str(eff_att_id or f"firm-{inv.law_firm_id}-unassigned")
            _bump(
                by_att_acc,
                att_key,
                {
                    "attorney_id": eff_att_id,
                    "attorney_name": att_obj.full_name if att_obj else "Unassigned Counsel",
                    "law_firm_name": firm_obj.name if firm_obj else None,
                },
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

            fy = inv.invoice_date.year
            _bump(
                by_year_acc,
                fy,
                {"financial_year": fy},
                inv_usd=line_share_invoiced,
                paid_usd=line_paid_usd,
                out_usd=line_out_usd,
                invoice_id=inv.id,
            )

        if inv_matched_usd > 0:
            if inv.status == "paid":
                paid_count += 1
            elif inv.status == "partially_paid":
                partial_count += 1
            else:
                open_count += 1

    # Aggregate quotations & approvals matching filters
    total_quoted_usd = Decimal("0")
    quote_variance_numerator = Decimal("0")
    filtered_q_inv_usd = Decimal("0")
    invs_by_q: dict[int, list[Invoice]] = {}
    for inv in invoices:
        if inv.id in matched_invoice_ids and inv.quotation_id is not None:
            invs_by_q.setdefault(inv.quotation_id, []).append(inv)

    for q in quotes:
        if q.status == "declined":
            continue
        if financial_year is not None and q.quote_date.year != financial_year:
            continue
        if law_firm_id is not None and q.law_firm_id != law_firm_id:
            continue
        if attorney_id is not None and q.attorney_id != attorney_id:
            continue
        if family_id is not None and q.family_id != family_id:
            continue
        if jurisdiction_code is not None and q.jurisdiction_code != jurisdiction_code:
            continue

        q_usd = Decimal(str(q.total_usd))
        total_quoted_usd += q_usd
        if q.id in invs_by_q:
            quote_variance_numerator += sum((Decimal(str(i.total_usd)) for i in invs_by_q[q.id]), Decimal("0")) - q_usd
            filtered_q_inv_usd += sum((Decimal(str(i.total_usd)) for i in invs_by_q[q.id]), Decimal("0"))

        fam_obj = fam_map.get(q.family_id) if q.family_id else None
        _bump(
            by_family_acc,
            str(q.family_id or "unassigned"),
            {
                "family_id": q.family_id,
                "family_internal_ref": fam_obj.internal_ref if fam_obj else "Unassigned",
                "family_title": fam_obj.short_name or fam_obj.title if fam_obj else "General Portfolio",
            },
            quote_usd=q_usd,
        )
        jur_obj = jur_map.get(q.jurisdiction_code)
        _bump(
            by_jur_acc,
            q.jurisdiction_code,
            {"jurisdiction_code": q.jurisdiction_code, "jurisdiction_name": jur_obj.name if jur_obj else q.jurisdiction_code},
            quote_usd=q_usd,
        )
        firm_obj = firm_map.get(q.law_firm_id)
        _bump(
            by_firm_acc,
            q.law_firm_id,
            {"law_firm_id": q.law_firm_id, "law_firm_name": firm_obj.name if firm_obj else f"Firm #{q.law_firm_id}"},
            quote_usd=q_usd,
        )
        att_obj = att_map.get(q.attorney_id) if q.attorney_id else None
        _bump(
            by_att_acc,
            str(q.attorney_id or f"firm-{q.law_firm_id}-unassigned"),
            {
                "attorney_id": q.attorney_id,
                "attorney_name": att_obj.full_name if att_obj else "Unassigned Counsel",
                "law_firm_name": firm_obj.name if firm_obj else None,
            },
            quote_usd=q_usd,
        )
        _bump(by_year_acc, q.quote_date.year, {"financial_year": q.quote_date.year}, quote_usd=q_usd)

    total_approved_usd = Decimal("0")
    for ca in approvals:
        if ca.status == "cancelled":
            continue
        if financial_year is not None and ca.approval_date.year != financial_year:
            continue
        if law_firm_id is not None and ca.law_firm_id != law_firm_id:
            continue
        if attorney_id is not None and ca.attorney_id != attorney_id:
            continue
        if family_id is not None and ca.family_id != family_id:
            continue
        if jurisdiction_code is not None:
            ca_jurs = {app_map[li.application_id].jurisdiction_code for li in ca.line_items if li.application_id in app_map}
            if jurisdiction_code not in ca_jurs:
                continue
        total_approved_usd += Decimal(str(ca.approved_total_usd))

    no_filters = all(x is None for x in (financial_year, family_id, jurisdiction_code, law_firm_id, attorney_id))
    all_bank_fees_usd = sum((Decimal(str(p.bank_fee_usd)) for p in payments), Decimal("0"))
    all_settled_usd = sum((Decimal(str(p.total_settled_usd)) for p in payments), Decimal("0"))

    def _finalize(bucket: dict[Any, dict[str, Any]], sort_field: str = "invoiced_usd", reverse: bool = True) -> list[dict[str, Any]]:
        rows_out = []
        for rec in bucket.values():
            inv_ids = rec.pop("_inv_ids")
            rec["invoiced_usd"] = _f2(rec["invoiced_usd"])
            rec["paid_usd"] = _f2(rec["paid_usd"])
            rec["outstanding_usd"] = _f2(rec["outstanding_usd"])
            rec["quoted_usd"] = _f2(rec["quoted_usd"])
            rec["invoice_count"] = len(inv_ids)
            rows_out.append(rec)
        rows_out.sort(key=lambda r: r.get(sort_field, 0), reverse=reverse)
        return rows_out

    return {
        "base_currency": "USD",
        "summary_usd": {
            "quoted_usd": _f2(total_quoted_usd),
            "approved_usd": _f2(total_approved_usd),
            "invoiced_usd": _f2(total_invoiced_usd),
            "paid_settled_usd": _f2(all_settled_usd if no_filters else total_paid_invoice_usd),
            "bank_fees_usd": _f2(all_bank_fees_usd if no_filters else Decimal("0")),
            "outstanding_usd": _f2(total_outstanding_usd),
            "quote_to_invoice_variance_usd": _f2(quote_variance_numerator),
            "invoice_count": len(matched_invoice_ids),
            "open_invoice_count": open_count,
            "partial_invoice_count": partial_count,
            "paid_invoice_count": paid_count,
        },
        "available_filters": {"financial_years": available_years},
        "by_family": _finalize(by_family_acc),
        "by_application": _finalize(by_app_acc),
        "by_jurisdiction": _finalize(by_jur_acc),
        "by_law_firm": _finalize(by_firm_acc),
        "by_attorney": _finalize(by_att_acc),
        "by_financial_year": _finalize(by_year_acc, sort_field="financial_year", reverse=True),
    }


def get_application_financial_summary(db: Session, application_id: int) -> dict[str, Any]:
    rep = generate_expenditure_reports(db)
    app_row = next((r for r in rep["by_application"] if r["application_id"] == application_id), None)
    return {
        "currency": "USD",
        "invoiced_usd": app_row["invoiced_usd"] if app_row else 0.0,
        "paid_usd": app_row["paid_usd"] if app_row else 0.0,
        "outstanding_usd": app_row["outstanding_usd"] if app_row else 0.0,
        "invoice_count": app_row["invoice_count"] if app_row else 0,
    }


def _bucket_fee_usd(line_items: list[dict[str, Any]]) -> dict[str, float]:
    buckets = {
        "attorney_fee_usd": 0.0,
        "official_fee_usd": 0.0,
        "translation_fee_usd": 0.0,
        "other_fee_usd": 0.0,
    }
    for li in line_items:
        cat = str(li.get("fee_category") or "").lower()
        usd = float(li.get("amount_usd") or 0.0)
        if "official" in cat:
            buckets["official_fee_usd"] += usd
        elif "translat" in cat:
            buckets["translation_fee_usd"] += usd
        elif "attorney" in cat:
            buckets["attorney_fee_usd"] += usd
        else:
            buckets["other_fee_usd"] += usd
    return {k: round(v, 2) for k, v in buckets.items()}


def compare_quotations(
    db: Session,
    *,
    jurisdiction_code: str | None = None,
    stage: str | None = None,
    family_id: int | None = None,
    application_id: int | None = None,
    include_provisional_drafts: bool = True,
) -> dict[str, Any]:
    """
    Compare attorney quotations normalized to USD side-by-side while preserving original
    currencies, historical FX rates, line-item categories, and source documents.
    Provisional AI drafts remain strictly separated until manually verified.
    """
    from app.models.documents_system import AIAnalysis, AIDraft

    stmt = select(Quotation).order_by(Quotation.total_usd.asc(), Quotation.quote_date.desc())
    if jurisdiction_code:
        stmt = stmt.where(Quotation.jurisdiction_code == jurisdiction_code.strip().upper())
    if family_id is not None:
        stmt = stmt.where(Quotation.family_id == family_id)
    if application_id is not None:
        stmt = stmt.where(Quotation.application_id == application_id)

    quotes = list(db.execute(stmt).scalars().all())
    if stage and stage.strip():
        needle = stage.strip().lower()
        quotes = [q for q in quotes if needle in q.stage.lower()]

    serialized = _serialize_quotations(db, quotes)
    active_quotes = [q for q in serialized if q["status"] != "declined"] or serialized
    min_usd = min((q["total_usd"] for q in active_quotes), default=0.0)
    max_usd = max((q["total_usd"] for q in active_quotes), default=0.0)
    avg_usd = round(sum((q["total_usd"] for q in active_quotes), 0.0) / len(active_quotes), 2) if active_quotes else 0.0

    groups_acc: dict[tuple[str, str], list[dict[str, Any]]] = {}
    enriched_quotes: list[dict[str, Any]] = []
    for q in serialized:
        breakdown = _bucket_fee_usd(q["line_items"])
        delta_usd = round(q["total_usd"] - min_usd, 2) if active_quotes else 0.0
        delta_pct = round(((q["total_usd"] - min_usd) / min_usd) * 100.0, 1) if min_usd > 0 else 0.0
        item = {
            **q,
            "breakdown_usd": breakdown,
            "delta_from_lowest_usd": delta_usd,
            "delta_from_lowest_pct": delta_pct,
            "is_lowest": bool(active_quotes and q["total_usd"] == min_usd and q["status"] != "declined"),
        }
        enriched_quotes.append(item)
        groups_acc.setdefault((q["jurisdiction_code"], q["stage"]), []).append(item)

    groups_out: list[dict[str, Any]] = []
    for (jur, stg), gquotes in sorted(groups_acc.items()):
        g_active = [x for x in gquotes if x["status"] != "declined"] or gquotes
        g_min = min(x["total_usd"] for x in g_active)
        g_max = max(x["total_usd"] for x in g_active)
        for x in gquotes:
            x["group_delta_usd"] = round(x["total_usd"] - g_min, 2)
            x["group_is_lowest"] = bool(x["total_usd"] == g_min and x["status"] != "declined")
        groups_out.append(
            {
                "jurisdiction_code": jur,
                "stage": stg,
                "quotation_count": len(gquotes),
                "lowest_total_usd": round(g_min, 2),
                "highest_total_usd": round(g_max, 2),
                "spread_usd": round(g_max - g_min, 2),
                "quotations": gquotes,
            }
        )

    provisional_drafts: list[dict[str, Any]] = []
    if include_provisional_drafts:
        draft_rows = db.execute(
            select(AIDraft, AIAnalysis, Document)
            .join(AIAnalysis, AIDraft.analysis_id == AIAnalysis.id)
            .join(Document, AIAnalysis.document_id == Document.id)
            .where(AIDraft.target_entity_type == "quotation", AIDraft.review_status == "pending_review")
            .order_by(AIDraft.created_at.desc(), AIDraft.id.desc())
        ).all()
        for dr, an, doc in draft_rows:
            payload = json.loads(dr.proposed_payload_json)
            p_jur = (payload.get("jurisdiction_code") or "").upper()
            p_stage = str(payload.get("stage") or "")
            p_fam = payload.get("family_id") or payload.get("suggested_family_id")
            p_app = payload.get("application_id") or payload.get("suggested_application_id")
            if jurisdiction_code and p_jur != jurisdiction_code.strip().upper():
                continue
            if stage and stage.strip() and stage.strip().lower() not in p_stage.lower():
                continue
            if family_id is not None and p_fam != family_id:
                continue
            if application_id is not None and p_app != application_id:
                continue
            provisional_drafts.append(
                {
                    "draft_id": dr.id,
                    "analysis_id": an.id,
                    "review_status": dr.review_status,
                    "verification_status": "provisional",
                    "unverified": True,
                    "law_firm_name": payload.get("suggested_law_firm_name") or payload.get("law_firm_name"),
                    "jurisdiction_code": p_jur,
                    "stage": p_stage,
                    "quote_reference": payload.get("quote_reference"),
                    "quote_date": payload.get("quote_date"),
                    "currency": payload.get("currency"),
                    "total_original": payload.get("total_original"),
                    "fx_rate_to_usd_preview": payload.get("fx_rate_to_usd_preview"),
                    "estimated_total_usd": payload.get("estimated_total_usd"),
                    "line_items": payload.get("line_items") or [],
                    "source_document": _doc_brief(doc),
                }
            )

    return {
        "base_currency": "USD",
        "quotation_count": len(enriched_quotes),
        "lowest_total_usd": round(min_usd, 2),
        "highest_total_usd": round(max_usd, 2),
        "average_total_usd": avg_usd,
        "spread_usd": round(max_usd - min_usd, 2),
        "quotations": enriched_quotes,
        "groups": groups_out,
        "provisional_ai_draft_count": len(provisional_drafts),
        "provisional_ai_drafts": provisional_drafts,
    }
