from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.domain import (
    CostApprovalCreate,
    CostApprovalUpdate,
    ExchangeRateCreate,
    ExchangeRateOut,
    InvoiceCreate,
    InvoiceUpdate,
    PaymentCreate,
    QuotationCreate,
    QuotationUpdate,
)
from app.services.financial_service import (
    compare_quotations,
    create_cost_approval,
    create_exchange_rate,
    create_invoice,
    create_payment,
    create_quotation,
    generate_expenditure_reports,
    list_cost_approvals,
    list_exchange_rates,
    list_invoices,
    list_payments,
    list_quotations,
    update_cost_approval,
    update_invoice,
    update_quotation,
)

router = APIRouter(tags=["financials"])


@router.get("/financials/exchange-rates", response_model=list[ExchangeRateOut])
def get_exchange_rates(db: Session = Depends(get_db)):
    return list_exchange_rates(db)


@router.post("/financials/exchange-rates", response_model=ExchangeRateOut, status_code=201)
def add_exchange_rate(payload: ExchangeRateCreate, db: Session = Depends(get_db)):
    return create_exchange_rate(db, payload.model_dump())


@router.get("/financials/quotations")
def get_quotations(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_quotations(db)


@router.get("/financials/quotations/compare")
def get_quotations_comparison(
    jurisdiction_code: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    family_id: int | None = Query(default=None),
    application_id: int | None = Query(default=None),
    include_provisional_drafts: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compare_quotations(
        db=db,
        jurisdiction_code=jurisdiction_code,
        stage=stage,
        family_id=family_id,
        application_id=application_id,
        include_provisional_drafts=include_provisional_drafts,
    )


@router.post("/financials/quotations", status_code=201)
def add_quotation(payload: QuotationCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    return create_quotation(db, payload.model_dump())


@router.patch("/financials/quotations/{quotation_id}")
def patch_quotation(
    quotation_id: int, payload: QuotationUpdate, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return update_quotation(db, quotation_id, payload.model_dump(exclude_unset=True))


@router.get("/financials/approvals")
def get_cost_approvals(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_cost_approvals(db)


@router.post("/financials/approvals", status_code=201)
def add_cost_approval(payload: CostApprovalCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    return create_cost_approval(db, payload.model_dump())


@router.patch("/financials/approvals/{approval_id}")
def patch_cost_approval(
    approval_id: int, payload: CostApprovalUpdate, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return update_cost_approval(db, approval_id, payload.model_dump(exclude_unset=True))


@router.get("/financials/invoices")
def get_invoices(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_invoices(db)


@router.post("/financials/invoices", status_code=201)
def add_invoice(payload: InvoiceCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    return create_invoice(db, payload.model_dump())


@router.patch("/financials/invoices/{invoice_id}")
def patch_invoice(
    invoice_id: int, payload: InvoiceUpdate, db: Session = Depends(get_db)
) -> dict[str, Any]:
    return update_invoice(db, invoice_id, payload.model_dump(exclude_unset=True))


@router.get("/financials/payments")
def get_payments(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_payments(db)


@router.post("/financials/payments", status_code=201)
def add_payment(payload: PaymentCreate, db: Session = Depends(get_db)) -> dict[str, Any]:
    return create_payment(db, payload.model_dump())


@router.get("/financials/reports")
def get_expenditure_reports(
    financial_year: int | None = Query(default=None),
    family_id: int | None = Query(default=None),
    jurisdiction_code: str | None = Query(default=None),
    law_firm_id: int | None = Query(default=None),
    attorney_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return generate_expenditure_reports(
        db=db,
        financial_year=financial_year,
        family_id=family_id,
        jurisdiction_code=jurisdiction_code,
        law_firm_id=law_firm_id,
        attorney_id=attorney_id,
    )
