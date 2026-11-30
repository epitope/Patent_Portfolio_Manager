from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.financials import (
    CostApproval,
    ExchangeRate,
    Invoice,
    InvoiceLineItem,
    Payment,
    Quotation,
)


def test_four_stage_usd_lifecycle_and_multi_app_invoice(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        quote = db.execute(select(Quotation)).scalar_one()
        approval = db.execute(select(CostApproval)).scalar_one()
        invoice = db.execute(select(Invoice)).scalar_one()
        payment = db.execute(select(Payment)).scalar_one()

        # Verify original EUR currency and distinct historical FX rates preserved at each stage
        assert quote.currency == "EUR"
        assert quote.fx_rate_to_usd == Decimal("1.085000")
        assert quote.total_usd == Decimal("4340.0000")

        assert approval.currency == "EUR"
        assert approval.approved_total_usd == Decimal("4340.0000")

        assert invoice.currency == "EUR"
        assert invoice.fx_rate_to_usd == Decimal("1.090000")
        assert invoice.total_usd == Decimal("4360.0000")

        assert payment.currency_paid == "EUR"
        assert payment.actual_fx_rate_to_usd == Decimal("1.092000")
        assert payment.total_settled_usd == Decimal("4393.0000")

        # Verify single invoice splits cleanly across multiple distinct applications
        lines = db.execute(
            select(InvoiceLineItem).where(InvoiceLineItem.invoice_id == invoice.id)
        ).scalars().all()
        app_ids = {li.application_id for li in lines}
        assert len(lines) == 2
        assert len(app_ids) == 2
        assert sum(li.amount_usd for li in lines) == invoice.total_usd


def test_exchange_rates_enforce_usd_base_currency(isolated_env):
    SessionFactory = isolated_env["SessionFactory"]
    with SessionFactory() as db:
        bad_fx = ExchangeRate(
            from_currency="USD",
            to_currency="EUR",
            rate=Decimal("0.920000"),
            effective_date=date(2026, 11, 20),
            source="test",
        )
        db.add(bad_fx)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
