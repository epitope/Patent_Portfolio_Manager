"""Add SQLite triggers requiring traceable legal source before verifying deadline rules.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29 08:56:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_deadline_rules_verify_source_ins
        BEFORE INSERT ON deadline_rules
        FOR EACH ROW
        WHEN NEW.verification_status = 'verified'
         AND (
             LENGTH(TRIM(COALESCE(NEW.legal_basis, ''))) < 5
             OR LENGTH(TRIM(COALESCE(NEW.official_source, ''))) < 5
             OR (
                 LOWER(TRIM(COALESCE(NEW.official_source_url, ''))) NOT LIKE 'https://%'
                 AND LOWER(TRIM(COALESCE(NEW.official_source_url, ''))) NOT LIKE 'http://%'
             )
         )
        BEGIN
            SELECT RAISE(ABORT, 'A traceable legal_basis, official_source, and official_source_url (http/https) are required before marking a rule verified');
        END;
        """
    )

    op.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_deadline_rules_verify_source_upd
        BEFORE UPDATE ON deadline_rules
        FOR EACH ROW
        WHEN NEW.verification_status = 'verified'
         AND (
             LENGTH(TRIM(COALESCE(NEW.legal_basis, ''))) < 5
             OR LENGTH(TRIM(COALESCE(NEW.official_source, ''))) < 5
             OR (
                 LOWER(TRIM(COALESCE(NEW.official_source_url, ''))) NOT LIKE 'https://%'
                 AND LOWER(TRIM(COALESCE(NEW.official_source_url, ''))) NOT LIKE 'http://%'
             )
         )
        BEGIN
            SELECT RAISE(ABORT, 'A traceable legal_basis, official_source, and official_source_url (http/https) are required before marking a rule verified');
        END;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_deadline_rules_verify_source_upd;")
    op.execute("DROP TRIGGER IF EXISTS trg_deadline_rules_verify_source_ins;")
