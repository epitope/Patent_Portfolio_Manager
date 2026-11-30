from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CalendarConnection(Base):
    """
    Singleton local configuration and sync state for optional Google Calendar integration.
    Disabled by default. OAuth tokens and secrets are NEVER stored in SQLite (kept only
    in an excluded local 0600 JSON file outside backups).
    """

    __tablename__ = "calendar_connections"
    __table_args__ = (
        CheckConstraint(
            "connection_status IN ('disconnected', 'pending_auth', 'connected', 'revoked_or_expired', 'network_error')",
            name="ck_calendar_connection_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, default="google_calendar")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    connection_status: Mapped[str] = mapped_column(String(30), nullable=False, default="disconnected")
    account_label: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    calendar_id: Mapped[str] = mapped_column(String(200), nullable=False, default="primary")
    calendar_summary: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    client_id: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)

    # Strict outbound data minimization settings (all opt-in, all OFF by default)
    allow_provisional_sync: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_deadline_title: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_application_number: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    include_patent_title: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    create_advance_reminder_events: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    connected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    last_error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class CalendarEventMapping(Base):
    """
    Maps a local Patent Deadline (and event role such as primary due date or advance alert)
    to its corresponding remote Google Calendar event ID to ensure idempotent updates/deletes
    with zero duplicates.
    """

    __tablename__ = "calendar_event_mappings"
    __table_args__ = (
        CheckConstraint(
            "sync_status IN ('synced', 'pending_delete', 'deleted', 'error')",
            name="ck_calendar_mapping_status",
        ),
        Index("ix_calendar_event_mappings_dl_role", "deadline_id", "event_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deadline_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("deadlines.id", ondelete="SET NULL"), nullable=True, index=True
    )
    calendar_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    event_role: Mapped[str] = mapped_column(String(40), nullable=False, default="primary")
    gcal_event_id: Mapped[str] = mapped_column(String(240), nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    last_transmitted_summary: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    last_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    sync_status: Mapped[str] = mapped_column(String(30), nullable=False, default="synced")
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
