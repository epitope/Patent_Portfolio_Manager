from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DeadlineRule(Base):
    __tablename__ = "deadline_rules"
    __table_args__ = (
        CheckConstraint("period_value >= 0", name="ck_rule_period_non_neg"),
        CheckConstraint("period_unit IN ('days', 'months', 'years')", name="ck_rule_period_unit"),
        CheckConstraint(
            "classification IN ('statutory_non_extendable', 'statutory_extendable', 'annuity', 'procedural')",
            name="ck_rule_classification",
        ),
        CheckConstraint(
            "verification_status IN ('draft', 'verified', 'deprecated')",
            name="ck_rule_verification_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("jurisdictions.code", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    deadline_type: Mapped[str] = mapped_column(String(80), nullable=False)
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    trigger_event_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    period_value: Mapped[int] = mapped_column(Integer, nullable=False)
    period_unit: Mapped[str] = mapped_column(String(20), nullable=False)
    extension_period_value: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extension_period_unit: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    calculation_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    legal_basis: Mapped[str] = mapped_column(String(300), nullable=False)
    official_source: Mapped[str] = mapped_column(String(300), nullable=False)
    official_source_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    superseded_by_rule_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("deadline_rules.id", ondelete="SET NULL"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="draft")
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class Deadline(Base):
    __tablename__ = "deadlines"
    __table_args__ = (
        CheckConstraint(
            "classification IN ('statutory_non_extendable', 'statutory_extendable', 'annuity', 'internal_reminder')",
            name="ck_deadline_classification",
        ),
        CheckConstraint(
            "status IN ('upcoming', 'completed', 'waived', 'missed')",
            name="ck_deadline_status",
        ),
        CheckConstraint(
            "source_type IN ('manual', 'rule_generated', 'ai_extracted')",
            name="ck_deadline_source_type",
        ),
        CheckConstraint(
            "verification_status IN ('provisional', 'verified', 'rejected')",
            name="ck_deadline_verification_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("patent_applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prosecution_event_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("prosecution_events.id", ondelete="SET NULL"), nullable=True
    )
    rule_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("deadline_rules.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    final_extended_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="upcoming")
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, default="manual")
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="provisional")
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reminder_days_json: Mapped[str] = mapped_column(String(120), nullable=False, default="[90,60,30,14,7]")
    gcal_sync_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    gcal_privacy_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="redacted")
    gcal_event_id: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    gcal_last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    gcal_sync_hash: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    change_logs: Mapped[list["DeadlineChangeLog"]] = relationship(
        back_populates="deadline", cascade="all, delete-orphan"
    )


class DeadlineUnlockToken(Base):
    """
    Transient single-transaction unlock token checked by SQLite triggers on `deadlines`.
    Only created during explicit manual unlock operations with a recorded user reason,
    and removed before the transaction commits.
    """

    __tablename__ = "deadline_unlock_tokens"

    deadline_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("deadlines.id", ondelete="CASCADE"), primary_key=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    unlocked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DeadlineChangeLog(Base):
    __tablename__ = "deadline_change_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deadline_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("deadlines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    change_source: Mapped[str] = mapped_column(String(40), nullable=False)
    field_name: Mapped[str] = mapped_column(String(80), nullable=False)
    old_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    new_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    deadline: Mapped["Deadline"] = relationship(back_populates="change_logs")
