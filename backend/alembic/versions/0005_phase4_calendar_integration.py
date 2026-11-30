"""Phase 4 Google Calendar integration tables (local config & idempotent event mappings).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29 13:15:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "calendar_connections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("connection_status", sa.String(length=30), nullable=False),
        sa.Column("account_label", sa.String(length=160), nullable=True),
        sa.Column("calendar_id", sa.String(length=200), nullable=False),
        sa.Column("calendar_summary", sa.String(length=200), nullable=True),
        sa.Column("client_id", sa.String(length=240), nullable=True),
        sa.Column("allow_provisional_sync", sa.Boolean(), nullable=False),
        sa.Column("include_deadline_title", sa.Boolean(), nullable=False),
        sa.Column("include_application_number", sa.Boolean(), nullable=False),
        sa.Column("include_patent_title", sa.Boolean(), nullable=False),
        sa.Column("create_advance_reminder_events", sa.Boolean(), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=40), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "connection_status IN ('disconnected', 'pending_auth', 'connected', 'revoked_or_expired', 'network_error')",
            name="ck_calendar_connection_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider"),
    )

    op.create_table(
        "calendar_event_mappings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("deadline_id", sa.Integer(), nullable=True),
        sa.Column("calendar_id", sa.String(length=200), nullable=False),
        sa.Column("event_role", sa.String(length=40), nullable=False),
        sa.Column("gcal_event_id", sa.String(length=240), nullable=False),
        sa.Column("payload_hash", sa.String(length=80), nullable=False),
        sa.Column("last_transmitted_summary", sa.String(length=300), nullable=True),
        sa.Column("last_due_date", sa.Date(), nullable=True),
        sa.Column("sync_status", sa.String(length=30), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "sync_status IN ('synced', 'pending_delete', 'deleted', 'error')",
            name="ck_calendar_mapping_status",
        ),
        sa.ForeignKeyConstraint(["deadline_id"], ["deadlines.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_calendar_event_mappings_deadline_id", "calendar_event_mappings", ["deadline_id"], unique=False)
    op.create_index("ix_calendar_event_mappings_calendar_id", "calendar_event_mappings", ["calendar_id"], unique=False)
    op.create_index(
        "ix_calendar_event_mappings_gcal_event_id", "calendar_event_mappings", ["gcal_event_id"], unique=False
    )
    op.create_index(
        "ix_calendar_event_mappings_dl_role",
        "calendar_event_mappings",
        ["deadline_id", "event_role"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_calendar_event_mappings_dl_role", table_name="calendar_event_mappings")
    op.drop_index("ix_calendar_event_mappings_gcal_event_id", table_name="calendar_event_mappings")
    op.drop_index("ix_calendar_event_mappings_calendar_id", table_name="calendar_event_mappings")
    op.drop_index("ix_calendar_event_mappings_deadline_id", table_name="calendar_event_mappings")
    op.drop_table("calendar_event_mappings")
    op.drop_table("calendar_connections")
