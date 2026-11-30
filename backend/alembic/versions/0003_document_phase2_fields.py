"""Add Phase 2 document metadata, OCR tracking, versioning, and unique link constraint.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29 09:26:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("is_latest_version", sa.Boolean(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column("documents", sa.Column("page_count", sa.Integer(), nullable=True))
    op.add_column("documents", sa.Column("extraction_method", sa.String(length=40), nullable=True))
    op.add_column(
        "documents",
        sa.Column("ocr_applied", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("documents", sa.Column("document_date", sa.Date(), nullable=True))
    op.add_column("documents", sa.Column("tags", sa.String(length=300), nullable=True))
    op.add_column("documents", sa.Column("notes", sa.Text(), nullable=True))

    op.create_index(
        "uq_document_links_doc_entity",
        "document_links",
        ["document_id", "entity_type", "entity_id"],
        unique=True,
    )

    op.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_documents_ai AFTER INSERT ON documents BEGIN
        INSERT INTO documents_fts(rowid, title, original_filename, extracted_text)
        VALUES (new.id, new.title, new.original_filename, COALESCE(new.extracted_text, ''));
    END;
    """)

    op.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_documents_ad AFTER DELETE ON documents BEGIN
        INSERT INTO documents_fts(documents_fts, rowid, title, original_filename, extracted_text)
        VALUES ('delete', old.id, old.title, old.original_filename, COALESCE(old.extracted_text, ''));
    END;
    """)

    op.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_documents_au AFTER UPDATE ON documents BEGIN
        INSERT INTO documents_fts(documents_fts, rowid, title, original_filename, extracted_text)
        VALUES ('delete', old.id, old.title, old.original_filename, COALESCE(old.extracted_text, ''));
        INSERT INTO documents_fts(rowid, title, original_filename, extracted_text)
        VALUES (new.id, new.title, new.original_filename, COALESCE(new.extracted_text, ''));
    END;
    """)

    op.execute("INSERT INTO documents_fts(documents_fts) VALUES('rebuild');")


def downgrade() -> None:
    op.drop_index("uq_document_links_doc_entity", table_name="document_links")

    op.drop_column("documents", "notes")
    op.drop_column("documents", "tags")
    op.drop_column("documents", "document_date")
    op.drop_column("documents", "ocr_applied")
    op.drop_column("documents", "extraction_method")
    op.drop_column("documents", "page_count")
    op.drop_column("documents", "is_latest_version")
