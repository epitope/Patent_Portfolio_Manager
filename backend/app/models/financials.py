from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExchangeRate(Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        CheckConstraint("to_currency = 'USD'", name="ck_fx_to_usd"),
        CheckConstraint("rate > 0", name="ck_fx_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_currency: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    to_currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USD")
    rate: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(60), nullable=False, default="manual")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Quotation(Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    law_firm_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("law_firms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    attorney_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("attorneys.id", ondelete="SET NULL"), nullable=True
    )
    family_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_families.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="SET NULL"), nullable=True
    )
    jurisdiction_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("jurisdictions.code", ondelete="RESTRICT"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    quote_reference: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    quote_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    fx_rate_to_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    fx_rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    total_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="received")
    source_document_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    line_items: Mapped[list["QuotationLineItem"]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan"
    )


class QuotationLineItem(Base):
    __tablename__ = "quotation_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="SET NULL"), nullable=True
    )
    fee_category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    amount_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    is_estimate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    quotation: Mapped["Quotation"] = relationship(back_populates="line_items")


class CostApproval(Base):
    __tablename__ = "cost_approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quotation_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True
    )
    law_firm_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("law_firms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    attorney_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("attorneys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    family_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_families.id", ondelete="SET NULL"), nullable=True
    )
    approval_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    fx_rate_to_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    approved_total_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    approved_total_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="approved")
    source_document_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    line_items: Mapped[list["CostApprovalLineItem"]] = relationship(
        back_populates="cost_approval", cascade="all, delete-orphan"
    )


class CostApprovalLineItem(Base):
    __tablename__ = "cost_approval_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cost_approval_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("cost_approvals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quotation_line_item_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("quotation_line_items.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="SET NULL"), nullable=True
    )
    fee_category: Mapped[str] = mapped_column(String(40), nullable=False)
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    approved_amount_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    approved_amount_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)

    cost_approval: Mapped["CostApproval"] = relationship(back_populates="line_items")


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    law_firm_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("law_firms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    attorney_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("attorneys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quotation_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("quotations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    cost_approval_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("cost_approvals.id", ondelete="SET NULL"), nullable=True
    )
    invoice_number: Mapped[str] = mapped_column(String(80), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    fx_rate_to_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    fx_rate_date: Mapped[date] = mapped_column(Date, nullable=False)
    subtotal_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    tax_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False, default=Decimal("0"))
    total_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    total_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="received")
    source_document_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )


class InvoiceLineItem(Base):
    __tablename__ = "invoice_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    family_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_families.id", ondelete="SET NULL"), nullable=True
    )
    cost_approval_line_item_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("cost_approval_line_items.id", ondelete="SET NULL"), nullable=True
    )
    fee_category: Mapped[str] = mapped_column(String(40), nullable=False)
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    amount_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    amount_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(60), nullable=False, default="wire_transfer")
    currency_paid: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_paid_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    actual_fx_rate_to_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    bank_fee_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False, default=Decimal("0"))
    total_settled_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    reference_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    receipt_document_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    allocations: Mapped[list["PaymentAllocation"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan"
    )


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    payment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("payments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    allocated_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    allocated_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)

    payment: Mapped["Payment"] = relationship(back_populates="allocations")


class ForecastAssumption(Base):
    __tablename__ = "forecast_assumptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    jurisdiction_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("jurisdictions.code", ondelete="RESTRICT"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    estimated_amount_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    estimated_amount_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    annuity_year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(80), nullable=False, default="baseline")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class ForecastScenario(Base):
    __tablename__ = "forecast_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    horizon_years: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    is_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    items: Mapped[list["ForecastItem"]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )


class ForecastItem(Base):
    __tablename__ = "forecast_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("forecast_scenarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    family_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_families.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="SET NULL"), nullable=True
    )
    jurisdiction_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("jurisdictions.code", ondelete="RESTRICT"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    projected_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), nullable=False)
    estimated_original: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    fx_rate_to_usd: Mapped[Decimal] = mapped_column(Numeric(16, 6), nullable=False)
    estimated_usd: Mapped[Decimal] = mapped_column(Numeric(16, 4), nullable=False)
    probability_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    scenario: Mapped["ForecastScenario"] = relationship(back_populates="items")
