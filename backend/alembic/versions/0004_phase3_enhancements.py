"""Phase 3 enhancements: firm contacts, financial linkage columns, and calculated-deadline provisional lock trigger.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29 10:15:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("law_firms", sa.Column("contact_email", sa.String(length=160), nullable=True))
    op.add_column("law_firms", sa.Column("contact_phone", sa.String(length=60), nullable=True))
    op.add_column("law_firms", sa.Column("address", sa.Text(), nullable=True))

    op.execute(
        "ALTER TABLE cost_approvals ADD COLUMN attorney_id INTEGER REFERENCES attorneys(id) ON DELETE SET NULL;"
    )
    op.execute(
        "ALTER TABLE cost_approvals ADD COLUMN source_document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL;"
    )
    op.create_index("ix_cost_approvals_attorney_id", "cost_approvals", ["attorney_id"], unique=False)

    op.execute(
        "ALTER TABLE invoices ADD COLUMN attorney_id INTEGER REFERENCES attorneys(id) ON DELETE SET NULL;"
    )
    op.execute(
        "ALTER TABLE invoices ADD COLUMN quotation_id INTEGER REFERENCES quotations(id) ON DELETE SET NULL;"
    )
    op.execute(
        "ALTER TABLE invoices ADD COLUMN cost_approval_id INTEGER REFERENCES cost_approvals(id) ON DELETE SET NULL;"
    )
    op.create_index("ix_invoices_attorney_id", "invoices", ["attorney_id"], unique=False)
    op.create_index("ix_invoices_quotation_id", "invoices", ["quotation_id"], unique=False)

    op.execute("""
    CREATE TRIGGER IF NOT EXISTS trg_deadlines_calculated_must_be_provisional
    BEFORE INSERT ON deadlines
    FOR EACH ROW
    WHEN NEW.source_type = 'rule_generated' AND NEW.verification_status != 'provisional'
    BEGIN
        SELECT RAISE(ABORT, 'Rule-calculated deadlines must always start as provisional until manually verified');
    END;
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_deadlines_calculated_must_be_provisional;")

    op.drop_index("ix_invoices_quotation_id", table_name="invoices")
    op.drop_index("ix_invoices_attorney_id", table_name="invoices")
    op.drop_column("invoices", "cost_approval_id")
    op.drop_column("invoices", "quotation_id")
    op.drop_column("invoices", "attorney_id")

    op.drop_index("ix_cost_approvals_attorney_id", table_name="cost_approvals")
    op.drop_column("cost_approvals", "source_document_id")
    op.drop_column("cost_approvals", "attorney_id")

    op.drop_column("law_firms", "address")
    op.drop_column("law_firms", "contact_phone")
    op.drop_column("law_firms", "contact_email")
