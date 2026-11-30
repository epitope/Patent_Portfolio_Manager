from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Jurisdiction(Base):
    __tablename__ = "jurisdictions"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_currency: Mapped[str] = mapped_column(String(10), nullable=False)
    default_language: Mapped[str] = mapped_column(String(40), nullable=False, default="English")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PatentFamily(Base):
    __tablename__ = "patent_families"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    internal_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    short_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    technology_area: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    earliest_priority_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    confidentiality_level: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unpublished_secret"
    )
    overall_status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    applications: Mapped[list["PatentApplication"]] = relationship(
        back_populates="family", cascade="all, delete-orphan"
    )


class PatentApplication(Base):
    __tablename__ = "patent_applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("patent_families.id", ondelete="CASCADE"), nullable=False, index=True
    )
    jurisdiction_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("jurisdictions.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    application_type: Mapped[str] = mapped_column(String(40), nullable=False)
    application_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    publication_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    patent_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    title: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    filing_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_priority_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    publication_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    grant_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiration_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    pta_pte_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="drafting")
    entity_size: Mapped[str] = mapped_column(String(30), nullable=False, default="small")
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    family: Mapped["PatentFamily"] = relationship(back_populates="applications")
    jurisdiction: Mapped["Jurisdiction"] = relationship()
    prosecution_events: Mapped[list["ProsecutionEvent"]] = relationship(
        back_populates="application", cascade="all, delete-orphan"
    )


class ApplicationRelationship(Base):
    __tablename__ = "application_relationships"
    __table_args__ = (
        CheckConstraint("parent_application_id != child_application_id", name="ck_rel_not_self"),
        UniqueConstraint(
            "parent_application_id",
            "child_application_id",
            "relationship_type",
            name="uq_rel_parent_child_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    parent_application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    child_application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(40), nullable=False)
    relationship_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ProsecutionEvent(Base):
    __tablename__ = "prosecution_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    mail_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    official_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    application: Mapped["PatentApplication"] = relationship(back_populates="prosecution_events")
